#!/bin/sh
# Prepare a container for the platform tests, as root: the packages it is given (a real Plasma
# Bigscreen, where the system has one), what the tests themselves need, and the person `tv` they
# run as.
#
#   setup.sh [--without-os-release] [PACKAGE...]
set -eu

without_os_release=
if [ "${1:-}" = --without-os-release ]; then
    without_os_release=1
    shift
fi

# "-NAME" removes, with zypper: the image has busybox's version of what a package needs. With apk,
# busybox stays what sh, sha256sum, grep and mktemp are.
if command -v dnf >/dev/null; then
    set -- util-linux curl openssl dbus-daemon flatpak "$@"
elif command -v zypper >/dev/null; then
    set -- curl openssl dbus-1-daemon flatpak shadow util-linux "$@"
elif command -v apt-get >/dev/null; then
    set -- curl openssl dbus-daemon python3-venv flatpak "$@"
else
    set -- curl openssl dbus flatpak "$@"
fi
sh "$(dirname "$0")/install.sh" "$@"

if command -v useradd >/dev/null; then
    useradd --create-home tv
else
    adduser -D tv
fi
python3 -m venv /opt/venv
/opt/venv/bin/pip install --quiet -e ".[kit]" "pytest-asyncio>=0.24" "pytest-cov>=7" "pytest-xdist>=3"
chown -R tv .

if [ -n "$without_os_release" ]; then
    rm -f /etc/os-release /usr/lib/os-release
fi
