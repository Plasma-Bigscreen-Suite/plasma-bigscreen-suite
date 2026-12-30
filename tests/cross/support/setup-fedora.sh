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

# Fedora's mirrors can be out of step with each other for a while, so try again.
for attempt in 1 2 3 4; do
    # shellcheck disable=SC2086
    dnf -y -q install --setopt=install_weak_deps=False $build $run $tests && break
    [ "$attempt" -lt 4 ] || exit 1
    sleep 20
done

# Without dbus-daemon the tests cannot run at all, so say it here.
command -v dbus-daemon
python3.12 --version
rpm -q qt6-qtbase qt6-qtdeclarative qt6-qtmultimedia qt6-qtwayland layer-shell-qt gcc cmake-data
