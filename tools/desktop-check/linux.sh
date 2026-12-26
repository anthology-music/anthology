#!/bin/sh
# Lints, tests, builds, packages and checks the desktop app inside the image of the Containerfile,
# with the repository mounted at /work. It adds a test authority to the container's trust store.
#
#   podman build -t anthology-desktop tools/desktop-check
#   mkdir -p .cache/desktop/{root,client,api-types}
#   podman run --rm --memory 8g --security-opt label=disable -v "$PWD:/work" \
#     -v "$PWD/.cache/desktop/root:/work/node_modules" \
#     -v "$PWD/.cache/desktop/client:/work/client/node_modules" \
#     -v "$PWD/.cache/desktop/api-types:/work/packages/api-types/node_modules" \
#     anthology-desktop /work/tools/desktop-check/linux.sh
#
# Parts, as arguments (default: both; CI runs them side by side):
#   lint  format, clippy and the tests of the native part
#   app   build the app and its packages, check it and run the WebDriver test
# ANTHOLOGY_DESKTOP_BUNDLES names the packages (default "deb,rpm", empty for none).
# install.sh then installs a package in a container of a distribution.
set -eu

# Only ever inside a container: it changes the trust store.
if [ ! -f /run/.containerenv ] && [ ! -f /.dockerenv ]; then
  echo "run this inside the container of tools/desktop-check/Containerfile" >&2
  exit 1
fi

export CARGO_HOME=/work/.cache/desktop/cargo
export CARGO_BUILD_JOBS="${CARGO_BUILD_JOBS:-4}"
export CI=true

parts="${*:-lint app}"
for part in $parts; do
  case "$part" in
  lint | app) ;;
  *)
    echo "unknown part: $part (lint, app)" >&2
    exit 2
    ;;
  esac
done

lint() {
  cd /work/client/src-tauri
  cargo fmt --check
  cargo clippy --locked --all-targets -- -D warnings
  cargo test --locked
  # The real credential store: a session bus and a Secret Service of this container only, its
  # keyring unlocked with a password that protects nothing.
  XDG_DATA_HOME="$(mktemp -d)" dbus-run-session -- sh -eu -c '
    printf container | gnome-keyring-daemon --unlock --components=secrets >/dev/null
    timeout 300 cargo test --locked -- --ignored the_system_store
  '
}

app() {
  cd /work
  pnpm install --frozen-lockfile --store-dir /work/.cache/desktop/pnpm-store --filter 'client...'
  cd client
  # The bundle folder is part of the cache: no package of an earlier version may stay in it.
  rm -rf src-tauri/target/release/bundle
  bundles="${ANTHOLOGY_DESKTOP_BUNDLES-deb,rpm}"
  if [ -n "$bundles" ]; then
    # The license texts every package ships (tauri.package.conf.json names the files).
    (cd /work && npm_config_store_dir=/work/.cache/desktop/pnpm-store \
      uv run --no-project --python 3.12 tools/licenses/generate.py \
      --desktop-notices client/src-tauri/target/notices/THIRD_PARTY_NOTICES.txt)
    pnpm exec tauri build --bundles "$bundles" --config src-tauri/tauri.package.conf.json \
      --ci -- --locked
  else
    pnpm exec tauri build --no-bundle --ci -- --locked
  fi

  cd /work
  app=client/src-tauri/target/release/anthology
  xvfb-run -a python3 tools/desktop-check/check.py --app "$app" --modify-trust-store
  # The negative case: a server that does not allow the app's origin (exit code 3).
  status=0
  xvfb-run -a python3 tools/desktop-check/check.py --app "$app" --only http --deny-origin ||
    status=$?
  if [ "$status" -ne 3 ]; then
    echo "the check did not notice a server that refuses the app (exit code $status)" >&2
    exit 1
  fi
  echo "the check fails for a server that refuses the app, as it should"
  # The WebDriver test against the real server, with media generated for it.
  client/e2e/desktop/session.sh
}

for part in $parts; do
  "$part"
done
