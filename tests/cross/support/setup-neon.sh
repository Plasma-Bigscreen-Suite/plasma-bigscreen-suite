#!/bin/sh
# Prepares an ubuntu:24.04 container with the live KDE neon "user" archive, the television's own
# packages, for .github/workflows/neon-live.yml only. No required check, release build or version
# proposal may use it (ci.yml, forbid-hosts). Run as root.
#
#     setup-neon.sh reach      exit 1 when the archive does not answer with its Release file
#     setup-neon.sh install    add the archive and install the packages
#
# The keyring is vendored and pinned by hash; its primary key fingerprint is
# 444D ABCF 3667 D028 3F89 4EDD E6D4 7362 5575 1E5D.
set -eu
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
archive=http://archive.neon.kde.org/user

case "${1:-}" in
    reach)
        curl --fail --silent --show-error --location --retry 3 --retry-all-errors --max-time 60 \
            --output /dev/null "$archive/dists/noble/InRelease"
        ;;
    install)
        echo "c4b8558bd2df11bfb3d35f736a2554cc62def7f40815520b3ee404bce4435412  $here/neon-archive-keyring.asc" | sha256sum -c -
        install -D -m 644 "$here/neon-archive-keyring.asc" /etc/apt/keyrings/neon-archive-keyring.asc
        printf 'Types: deb\nURIs: %s\nSuites: noble\nComponents: main\nSigned-By: /etc/apt/keyrings/neon-archive-keyring.asc\n' \
            "$archive" > /etc/apt/sources.list.d/neon.sources
        # The archive has no mirror: a slow or silent one is only asked again.
        sh "$here/../../platforms/install.sh" \
            build-essential cmake pkg-config \
            qt6-base-dev qt6-declarative-dev qt6-multimedia-dev qt6-wayland-dev libwayland-dev \
            liblayershellqtinterface-dev qt6-multimedia qt6-wayland layer-shell-qt libgl1-mesa-dri \
            dbus-daemon python3-venv
        dpkg-query -W qt6-base qt6-declarative qt6-multimedia layer-shell-qt
        ;;
    *)
        echo "usage: setup-neon.sh reach|install" >&2
        exit 2
        ;;
esac
