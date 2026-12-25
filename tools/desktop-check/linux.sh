#!/bin/sh
# Lints, tests, builds and checks the desktop app inside the image of the Containerfile, with the
# repository mounted at /work. It adds a test authority to the container's trust store.
#
#   podman build -t anthology-desktop tools/desktop-check
#   mkdir -p .cache/desktop/{root,client,api-types}
#   podman run --rm --memory 8g --security-opt label=disable -v "$PWD:/work" \
#     -v "$PWD/.cache/desktop/root:/work/node_modules" \
#     -v "$PWD/.cache/desktop/client:/work/client/node_modules" \
#     -v "$PWD/.cache/desktop/api-types:/work/packages/api-types/node_modules" \
#     anthology-desktop /work/tools/desktop-check/linux.sh
set -eu

# Only ever inside a container: it changes the trust store.
if [ ! -f /run/.containerenv ] && [ ! -f /.dockerenv ]; then
  echo "run this inside the container of tools/desktop-check/Containerfile" >&2
  exit 1
fi

export CARGO_HOME=/work/.cache/desktop/cargo
export CARGO_BUILD_JOBS="${CARGO_BUILD_JOBS:-4}"
export CI=true

cd /work
pnpm install --frozen-lockfile --store-dir /work/.cache/desktop/pnpm-store --filter 'client...'
cd client
pnpm exec tauri build --no-bundle -- --locked
cd src-tauri
cargo fmt --check
cargo clippy --locked --all-targets -- -D warnings
cargo test --locked
# The real credential store: a session bus and a Secret Service of this container only, its
# keyring unlocked with a password that protects nothing.
XDG_DATA_HOME="$(mktemp -d)" dbus-run-session -- sh -eu -c '
  printf container | gnome-keyring-daemon --unlock --components=secrets >/dev/null
  timeout 300 cargo test --locked -- --ignored the_system_store
'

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
