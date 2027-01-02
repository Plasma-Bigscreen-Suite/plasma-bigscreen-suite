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

install() {
    if command -v apk >/dev/null; then
        # busybox stays what sh, sha256sum, grep and mktemp are.
        apk add --no-cache curl openssl dbus flatpak "$@" && apk update
    elif command -v pacman >/dev/null; then
        pacman -Syu --noconfirm --needed curl openssl dbus flatpak "$@"
    elif command -v zypper >/dev/null; then
        # "-NAME" removes: the image has busybox's version of what a package needs.
        zypper --non-interactive install --no-recommends -- curl openssl dbus-1-daemon flatpak shadow \
            util-linux "$@"
    else
        apt-get update -qq &&
            apt-get install -y --no-install-recommends curl openssl dbus-daemon python3-venv flatpak "$@"
    fi
}

if command -v dnf >/dev/null; then
    sh "$(dirname "$0")/dnf-install.sh" util-linux curl openssl dbus-daemon flatpak "$@"
else
    # A mirror can lack for a while what its index already lists, so try again.
    for attempt in 1 2 3 4; do
        install "$@" && break
        [ "$attempt" != 4 ] || exit 1
        sleep 20
    done
fi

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
