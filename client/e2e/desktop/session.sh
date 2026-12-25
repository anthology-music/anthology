#!/bin/sh
# Runs the WebDriver test of the desktop app in a session of its own inside the container of
# tools/desktop-check: display, session bus, Secret Service and a sound server without a device.
# The app has to be built (see tools/desktop-check/linux.sh).
set -eu

# Only in a container: it starts a keyring and a sound server for the current user.
if [ ! -f /run/.containerenv ] && [ ! -f /.dockerenv ]; then
  echo "run this inside the container of tools/desktop-check/Containerfile" >&2
  exit 1
fi

session="$(mktemp -d)"
export XDG_RUNTIME_DIR="$session/runtime" XDG_DATA_HOME="$session/data"
mkdir -m 700 "$XDG_RUNTIME_DIR" "$XDG_DATA_HOME"
# The server of the test, outside the repository's own environment.
export UV_PROJECT_ENVIRONMENT="${UV_PROJECT_ENVIRONMENT:-/work/.cache/desktop/server-venv}"
export UV_CACHE_DIR="${UV_CACHE_DIR:-/work/.cache/desktop/uv-cache}"

cd "$(dirname "$0")/../.."
# The keyring's password protects nothing: the keyring lives as long as this test.
# Not with `exec`: xvfb-run waits for a signal of its X server, which never arrives if it is the
# first process of the container.
# A screen larger than the window: the default one squeezes texts to nothing.
xvfb-run -a -s "-screen 0 1280x1024x24" dbus-run-session -- sh -eu -c '
  printf container | gnome-keyring-daemon --unlock --components=secrets >/dev/null
  pulseaudio --start --exit-idle-time=-1
  pactl load-module module-null-sink >/dev/null
  exec pnpm e2e:desktop
'
