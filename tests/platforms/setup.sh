#!/bin/sh
# Prepare a container for the platform tests, as root: a real Plasma Bigscreen where the system
# packages one, what the tests themselves need, and the person `tv` they run as.
#
#   setup.sh [--without-os-release]
set -eu

if command -v dnf >/dev/null; then
    # python3.14: what doctor says to install beside a python3 that is too new.
    dnf install -y --setopt=install_weak_deps=False util-linux curl openssl dbus-daemon python3.14 \
        plasma-bigscreen qt6-qtbase-devel qt6-qtdeclarative layer-shell-qt kf6-kirigami flatpak
elif command -v apk >/dev/null; then
    # busybox stays what sh, sha256sum, grep and mktemp are.
    apk add --no-cache curl openssl dbus plasma-bigscreen qt6-qtbase-dev qt6-qtdeclarative \
        layer-shell-qt kirigami flatpak
    apk update
else
    apt-get install -y --no-install-recommends curl openssl dbus-daemon python3-venv flatpak
fi

if command -v useradd >/dev/null; then
    useradd --create-home tv
else
    adduser -D tv
fi
python3 -m venv /opt/venv
/opt/venv/bin/pip install --quiet -e ".[kit]" "pytest-asyncio>=0.24" "pytest-cov>=7"
chown -R tv .

if [ "${1:-}" = --without-os-release ]; then
    rm -f /etc/os-release /usr/lib/os-release
fi
