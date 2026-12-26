#!/bin/sh
# What concerns the Cargo feature `proof` on Linux (change app-delivery). `lint` is clippy with the
# feature, `build` in the image of the Containerfile makes a
# .deb with the Cargo feature `proof`, never one of a release; `link` in a throwaway Debian
# container installs it and lets the system open links, see proof.py; `play` installs it in a
# throwaway Debian or Ubuntu container and lets it play from its file service, see play.py.
#
#   podman run --rm --security-opt label=disable -v "$PWD:/work" … anthology-desktop \
#     /work/tools/desktop-check/proof.sh build          (mounts as for linux.sh)
#   podman run --rm --security-opt label=disable -v "$PWD:/work:ro" docker.io/library/debian:13 \
#     sh /work/tools/desktop-check/proof.sh link
#   podman run --rm --security-opt label=disable -v "$PWD:/work:ro" docker.io/library/debian:13 \
#     sh /work/tools/desktop-check/proof.sh play
set -eu

if [ ! -f /run/.containerenv ] && [ ! -f /.dockerenv ]; then
  echo "run this inside a container" >&2
  exit 1
fi

case "${1:-}" in
lint)
  export CARGO_HOME=/work/.cache/desktop/cargo
  export CARGO_BUILD_JOBS="${CARGO_BUILD_JOBS:-4}"
  cd /work/client/src-tauri
  cargo clippy --locked --all-targets --features proof -- -D warnings
  ;;
build)
  export CARGO_HOME=/work/.cache/desktop/cargo
  export CARGO_BUILD_JOBS="${CARGO_BUILD_JOBS:-4}"
  export CI=true
  cd /work
  pnpm install --frozen-lockfile --store-dir /work/.cache/desktop/pnpm-store --filter 'client...'
  cd client
  rm -rf src-tauri/target/release/bundle
  pnpm exec tauri build --bundles deb --features proof --ci -- --locked
  ;;
link)
  export DEBIAN_FRONTEND=noninteractive
  apt-get update
  # What a desktop has to open links, then the package.
  apt-get install -y --no-install-recommends dbus desktop-file-utils procps python3 xauth xdg-utils xvfb
  apt-get install -y --no-install-recommends \
    "$(dirname "$0")"/../../client/src-tauri/target/release/bundle/deb/*.deb
  grep -q 'x-scheme-handler/anthology' /usr/share/applications/Anthology.desktop
  dbus-run-session -- xvfb-run -a python3 "$(dirname "$0")/proof.py" link \
    --app /usr/bin/anthology --on-throwaway-machine
  ;;
play)
  export DEBIAN_FRONTEND=noninteractive
  apt-get update
  # The package as a user installs it, with what it and WebKitGTK recommend, and the decoder of
  # AAC: the package does not depend on it, Debian brings it along and on Ubuntu the manual
  # says to install it.
  apt-get install -y gstreamer1.0-libav \
    "$(dirname "$0")"/../../client/src-tauri/target/release/bundle/deb/*.deb
  # A desktop with GNOME's proxy settings, a sound server and the maker of the media.
  apt-get install -y --no-install-recommends dbus dbus-x11 dconf-gsettings-backend ffmpeg \
    glib-networking-services gsettings-desktop-schemas libglib2.0-bin procps pulseaudio pulseaudio-utils python3 xauth xvfb
  # The container has no user session of its own.
  session="$(mktemp -d)"
  export XDG_RUNTIME_DIR="$session/runtime" XDG_DATA_HOME="$session/data"
  mkdir -m 700 "$XDG_RUNTIME_DIR" "$XDG_DATA_HOME"
  xvfb-run -a dbus-run-session -- sh -eu -c '
    pulseaudio --start --exit-idle-time=-1
    pactl load-module module-null-sink >/dev/null
    exec python3 "$1/play.py" --app /usr/bin/anthology --on-throwaway-machine
  ' sh "$(cd "$(dirname "$0")" && pwd)"
  ;;
*)
  echo "usage: proof.sh lint|build|link|play" >&2
  exit 2
  ;;
esac
