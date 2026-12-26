#!/bin/sh
# Installs the Linux package of the desktop app in a fresh container of a distribution, with
# nothing but what the package declares (no recommended or weak dependencies), and checks the
# installed app with check.py. Debian and Ubuntu take the .deb, Fedora and openSUSE the .rpm.
# Also checks that the package recommends the decoder of AAC, which a normal installation then
# brings along (Fedora gets one through WebKitGTK).
#
#   podman run --rm --security-opt label=disable -v "$PWD:/work:ro" \
#     -v "$PWD/client/src-tauri/target/release/bundle:/packages:ro" \
#     docker.io/library/debian:13 sh /work/tools/desktop-check/install.sh /packages
set -eu

# Only ever inside a throwaway container: it installs packages and changes the trust store.
if [ ! -f /run/.containerenv ] && [ ! -f /.dockerenv ]; then
  echo "run this inside a container" >&2
  exit 1
fi
[ $# -eq 1 ] || { echo "usage: install.sh FOLDER-WITH-THE-PACKAGES" >&2; exit 2; }

# The one package of a kind in the folder or one below it. Without `find`, which not every
# container has.
package() {
  found=""
  count=0
  for file in "$1"/*."$2" "$1"/*/*."$2"; do
    [ -f "$file" ] || continue
    found="$file"
    count=$((count + 1))
  done
  [ "$count" -eq 1 ] || { echo "expected exactly one .$2 in $1, found $count" >&2; exit 1; }
  printf '%s\n' "$found"
}

# The app first, so that the tools of the check cannot bring along what it forgot to declare.
# shellcheck source=/dev/null
. /etc/os-release
case "$ID" in
debian | ubuntu)
  export DEBIAN_FRONTEND=noninteractive
  file="$(package "$1" deb)"
  dpkg-deb -f "$file" Recommends | grep -qw gstreamer1.0-libav ||
    { echo "the package does not recommend gstreamer1.0-libav" >&2; exit 1; }
  apt-get update
  apt-get install -y --no-install-recommends "$file"
  apt-get install -y --no-install-recommends ca-certificates openssl python3 xauth xvfb
  ;;
fedora)
  file="$(package "$1" rpm)"
  dnf install -y --setopt=install_weak_deps=False --nogpgcheck "$file"
  dnf install -y --setopt=install_weak_deps=False \
    openssl python3 xorg-x11-server-Xvfb xorg-x11-xauth
  ;;
opensuse*)
  file="$(package "$1" rpm)"
  zypper --non-interactive refresh
  rpm -qp --recommends "$file" | grep -qx gstreamer-plugins-libav ||
    { echo "the package does not recommend gstreamer-plugins-libav" >&2; exit 1; }
  # The package of a release is not signed.
  zypper --non-interactive --no-gpg-checks install --no-recommends --allow-unsigned-rpm "$file"
  zypper --non-interactive install --no-recommends openssl python3 xauth xvfb-run
  ;;
*)
  echo "no rule for the distribution $ID" >&2
  exit 1
  ;;
esac

test -x /usr/bin/anthology
for file in LICENSE THIRD_PARTY_LICENSES.md THIRD_PARTY_NOTICES.txt; do
  test -s "/usr/lib/Anthology/$file" ||
    { echo "the package did not install /usr/lib/Anthology/$file" >&2; exit 1; }
done
xvfb-run -a python3 "$(dirname "$0")/check.py" --app /usr/bin/anthology --modify-trust-store
echo "$PRETTY_NAME: the installed package passed"
