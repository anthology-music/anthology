#!/bin/sh
# Builds, lints and tests the Android app and runs its proof in an emulator, inside the image of
# the Containerfile with the repository mounted at /work. The image holds Google's Android SDK,
# whose license allows no redistribution: build it locally, never push it.
#
#   podman build -t anthology-android tools/android-check
#   mkdir -p .cache/android/{root,client,api-types,capacitor}
#   podman run --rm --device /dev/kvm --security-opt label=disable -v "$PWD:/work" \
#     -v "$PWD/.cache/android/root:/work/node_modules" \
#     -v "$PWD/.cache/android/client:/work/client/node_modules" \
#     -v "$PWD/.cache/android/api-types:/work/packages/api-types/node_modules" \
#     -v "$PWD/.cache/android/capacitor:/work/client/src-capacitor/node_modules" \
#     anthology-android /work/tools/android-check/linux.sh
#
# Parts, as arguments (default: both):
#   app    build the proof build of the app, its unit tests and Android's lint
#   proof  boot an emulator, install the app and run client/e2e/android (needs /dev/kvm and `app`)
# ANTHOLOGY_ANDROID_IMAGES names the system images of the proof (default "37.2"; the
# Containerfile also holds "35"). Arguments after "--" go to the test runner.
set -eu

# Only ever inside a container: it creates virtual devices and installs packages.
if [ ! -f /run/.containerenv ] && [ ! -f /.dockerenv ]; then
  echo "run this inside the container of tools/android-check/Containerfile" >&2
  exit 1
fi

cache=/work/.cache/android
export GRADLE_USER_HOME="$cache/gradle" ANDROID_AVD_HOME="$cache/avd"
export UV_CACHE_DIR="$cache/uv" UV_PYTHON_DOWNLOADS=manual ANTHOLOGY_E2E_VENVS="$cache"
export CI=true
package=io.github.anthology_music.anthology
apk=/work/client/src-capacitor/android/app/build/outputs/apk/debug/app-debug.apk
mkdir -p "$ANDROID_AVD_HOME"

parts=""
while [ $# -gt 0 ] && [ "$1" != "--" ]; do
  case "$1" in
  app | proof) parts="$parts $1" ;;
  *)
    echo "unknown part: $1 (app, proof)" >&2
    exit 2
    ;;
  esac
  shift
done
[ "${1:-}" != "--" ] || shift

app() {
  cd /work
  pnpm install --frozen-lockfile --store-dir "$cache/pnpm-store" --filter 'client...'
  (cd client/src-capacitor && npm ci --cache "$cache/npm")
  (cd client && node scripts/android-client.mjs --proof)
  (cd client/src-capacitor/android && ./gradlew -Pproof testDebugUnitTest lintDebug assembleDebug)
  python3 tools/licenses/generate.py --check-apk "$apk"
}

emulator_pid=""
stop_emulator() {
  [ -n "$emulator_pid" ] || return 0
  adb emu kill >/dev/null 2>&1 || kill "$emulator_pid" 2>/dev/null || true
  wait "$emulator_pid" 2>/dev/null || true
  emulator_pid=""
}

boot() {
  name="anthology-$1"
  echo no | avdmanager create avd --force -n "$name" -d pixel_6 \
    -k "system-images;android-$1;default;x86_64" >/dev/null
  # "guest": with SwiftShader of the host the emulator crashed in a container.
  emulator -avd "$name" -no-window -no-audio -no-boot-anim -no-snapshot -no-metrics \
    -wipe-data -memory 3072 -gpu guest >"$cache/emulator-$1.log" 2>&1 &
  emulator_pid=$!
  seconds=0
  until [ "$(timeout 5 adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = 1 ]; do
    if ! kill -0 "$emulator_pid" 2>/dev/null || [ "$seconds" -ge 300 ]; then
      tail -20 "$cache/emulator-$1.log" >&2
      echo "the emulator did not boot" >&2
      exit 1
    fi
    sleep 2
    seconds=$((seconds + 2))
  done
}

proof() {
  (cd /work/server && UV_PROJECT_ENVIRONMENT="$cache/server-venv" uv sync --frozen)
  (cd /work/services/tagger && UV_PROJECT_ENVIRONMENT="$cache/tagger-venv" uv sync --frozen)
  trap stop_emulator EXIT INT TERM
  for image in ${ANTHOLOGY_ANDROID_IMAGES:-37.2}; do
    boot "$image"
    adb install -r "$apk"
    echo "Android $image, $(adb shell dumpsys webviewupdate | grep -m1 'Current WebView package' | tr -d '\r')"
    (cd /work/client && ./node_modules/.bin/vitest run --config e2e/android/vitest.config.ts "$@")
    stop_emulator
  done
  adb kill-server
}

for part in ${parts:-app proof}; do
  "$part" "$@"
done
