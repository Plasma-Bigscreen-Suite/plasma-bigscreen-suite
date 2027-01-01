#!/bin/sh
# Prepares the Fedora container of the cross-repository tests (.github/workflows/cross.yml): what
# the pinned Glance and Ambient sources need to build and run, and what the tests need. Run as
# root. The suite owns this list: the setup scripts inside the components' releases are never run,
# so a release keeps building here whatever archive its own CI used.
set -eu

# Glance and Ambient: a C++ compiler, CMake, Qt 6 and LayerShellQt. WaylandClient is in qtbase
# from Qt 6.10 on, its scanner tools in qtwayland.
build="cmake gcc-c++ git pkgconf-pkg-config
    qt6-qtbase-devel qt6-qtdeclarative-devel qt6-qtmultimedia-devel qt6-qtwayland-devel
    layer-shell-qt-devel wayland-devel mesa-libGL-devel"
# Running them offscreen: the software GL driver and a font.
run="qt6-qtmultimedia qt6-qtwayland layer-shell-qt mesa-dri-drivers dejavu-sans-fonts"
# The tests and the Python components: Python 3.12 is what the television runs.
tests="dbus-daemon python3.12"

# shellcheck disable=SC2086
sh "$(dirname "$0")/../../platforms/dnf-install.sh" $build $run $tests

# Without dbus-daemon the tests cannot run at all, so say it here.
command -v dbus-daemon
python3.12 --version
rpm -q qt6-qtbase qt6-qtdeclarative qt6-qtmultimedia qt6-qtwayland layer-shell-qt gcc cmake-data
