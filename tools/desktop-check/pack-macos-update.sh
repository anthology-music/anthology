#!/bin/sh
# Packs the app bundle as Tauri's updater expects it (a gzipped tar with `Anthology.app` at its
# top), next to the bundle. Tauri's own `createUpdaterArtifacts` would need the private key in
# the build, which no build has (change app-delivery). Run on macOS.
#
#   pack-macos-update.sh <folder with Anthology.app> <version> <architecture>
set -eu
[ $# -eq 3 ] || { echo "usage: pack-macos-update.sh FOLDER VERSION ARCHITECTURE" >&2; exit 2; }
test -d "$1/Anthology.app"
archive="$1/Anthology_$2_$3.app.tar.gz"
# Without this, macOS adds `._` files of extended attributes, which the updater cannot unpack.
COPYFILE_DISABLE=1 tar -czf "$archive" -C "$1" Anthology.app

# As the updater unpacks it, and the signature of the bundle still holds.
unpacked="$(mktemp -d)"
tar -xzf "$archive" -C "$unpacked"
codesign --verify --deep --strict "$unpacked/Anthology.app"
rm -rf "$unpacked"
echo "$archive"
