"""The probe's parts, and that nothing missing, cut off, garbled or slow stops it."""

import ast
import io
import json
import os
import stat
import struct
import subprocess
import sys
import tempfile
import typing
from contextlib import redirect_stderr
from pathlib import Path

import pytest

from bigscreen_suite import probe
from tests.fixtures import platforms
from tests.fixtures.platforms import GLIBC, MUSL, Tree, elf

SOURCE = Path(probe.__file__)


@pytest.fixture
def tree(tmp_path) -> Tree:
    return Tree(tmp_path.resolve())


def host(tree: Tree, **environ: str) -> probe.Host:
    return platforms.Asked(platforms.environment(tree, **environ))


def facts(tree: Tree, only: str, **environ: str) -> dict:
    return platforms.report(platforms.environment(tree, **environ), only)["facts"]


def test_the_file_stands_alone_and_parses_as_python_3_9():
    text = SOURCE.read_text()
    tree = ast.parse(text, feature_version=(3, 9))
    imported = {
        name.split(".")[0]
        for node in ast.walk(tree)
        for name in (
            [alias.name for alias in node.names]
            if isinstance(node, ast.Import)
            else [node.module or "."]
            if isinstance(node, ast.ImportFrom)
            else []
        )
    }
    assert imported <= set(sys.stdlib_module_names)
    assert "tomllib" not in imported


# Facts.


def test_versions():
    assert probe.leading_version("4:6.8.4-0zneon+24.04") == "6.8.4"
    assert probe.leading_version("v1.2") == "1.2"
    assert probe.leading_version("") is None
    assert probe.version_fact("6.12.0", "x")["confidence"] == "exact"
    git = probe.version_fact("6.8.80git", "x")
    assert (git["value"], git["confidence"], git["note"]) == ("6.8.80", "derived", "from 6.8.80git")
    odd = probe.version_fact("master", "x")
    assert (odd["value"], odd["confidence"], odd["note"]) == (None, "unknown", "not a version: master")
    assert probe.version_fact(None, "x")["note"] == ""


def test_sources_that_disagree_are_ambiguous():
    first, second = probe.fact("6.12.0", "one"), probe.fact("6.11", "two")
    settled = probe.settle([probe.fact(None), first, probe.fact("6.12", "same"), second])
    assert (settled["value"], settled["confidence"]) == ("6.12.0", "ambiguous")
    assert settled["alternatives"] == ["6.11: two"]
    nothing = probe.settle([probe.fact(None, note="no a"), probe.fact(None, note="no b")])
    assert (nothing["value"], nothing["note"]) == (None, "no a; no b")
    assert probe.settle([probe.fact(None)], "why")["note"] == "why"
    assert probe.settle([probe.fact(True), probe.fact(False, "b")])["alternatives"] == ["False: b"]


def test_a_fact_that_is_not_there_is_unknown():
    assert probe.lookup({"a": {"b": probe.fact(1)}}, "a.b")["value"] == 1
    for path in ("a", "a.b.c.d", "z"):
        assert probe.lookup({"a": {"b": probe.fact(1)}}, path)["confidence"] == "unknown"


# ELF files.


@pytest.mark.parametrize("bits", [32, 64])
@pytest.mark.parametrize("order", ["<", ">"])
def test_elf_headers_dynamic_sections_and_versions(bits, order):
    data = elf(
        machine=183,
        bits=bits,
        order=order,
        interpreter=GLIBC,
        needed=["libc.so.6", "libm.so.6"],
        soname="liba.so.1",
        runpath="$ORIGIN/../lib::/opt/lib",
        defines=["A_1", "A_2"],
        requires={"libc.so.6": ["GLIBC_2.2.5", "GLIBC_2.38"], "libm.so.6": ["GLIBC_2.29"]},
    )
    read = probe.read_elf(data)
    assert (read.machine, read.bits, read.endianness) == ("aarch64", bits, {"<": "little", ">": "big"}[order])
    assert (read.interpreter, read.needed, read.soname) == (GLIBC, ["libc.so.6", "libm.so.6"], "liba.so.1")
    assert read.search == ["$ORIGIN/../lib", "/opt/lib"]
    assert read.defines == {"A_1", "A_2"}
    assert read.requires == {"libc.so.6": ["GLIBC_2.2.5", "GLIBC_2.38"], "libm.so.6": ["GLIBC_2.29"]}


def test_elf_odds():
    assert probe.read_elf(elf(runpath="/x", old_rpath=True)).search == ["/x"]
    assert probe.read_elf(elf(machine=999)).machine == "elf-999"
    # A dynamic section without a string table says nothing; it is not an error.
    data = bytearray(elf())
    at = data.index(struct.pack("<q", 5))
    data[at : at + 8] = struct.pack("<q", 6)
    assert probe.read_elf(bytes(data)).needed == []


def test_no_cut_off_or_garbled_file_is_an_error():
    whole = elf(interpreter=GLIBC, needed=["a"], defines=["A_1"], requires={"a": ["B_1"]})
    assert probe.read_elf(b"") is None
    assert probe.read_elf(b"\x7fELF") is None
    assert probe.read_elf(b"\x7fELF\x09\x01" + bytes(100)) is None
    for size in range(0, len(whole), 7):
        probe.read_elf(whole[:size])
    for at in range(len(whole)):
        garbled = bytearray(whole)
        garbled[at] ^= 0xFF
        probe.read_elf(bytes(garbled))
    # An address outside the file.
    outside = bytearray(whole)
    at = whole.index(struct.pack("<q", 5))
    outside[at + 8 : at + 16] = struct.pack("<Q", 1 << 40)
    assert probe.read_elf(bytes(outside)) is None


def test_loaders_and_architecture_names():
    names = {GLIBC: "glibc", "/lib/ld64.so.2": "glibc", "/lib/ld-2.17.so": "glibc", MUSL: "musl"}
    assert {name: probe.libc_kind(name) for name in names} == names
    assert probe.libc_kind("/libexec/ld-elf.so.1") == "other"
    assert [probe.machine_name(n) for n in ("AMD64", "arm64", "armv7l", "i686")] == [
        "x86_64",
        "aarch64",
        "arm",
        "i386",
    ]
    assert probe.highest(["GLIBC_2.9", "GLIBC_2.38", "GLIBC_PRIVATE"], "GLIBC_") == "2.38"
    assert probe.highest([], "GLIBC_") is None
    assert probe.qt_built_for(b"x" + platforms.qt_note(6, 11)) == "6.11"
    assert probe.qt_built_for(platforms.qt_note(5, 15)) == probe.qt_built_for(b"none") == ""


# Files, links and programs of the probed system.


def test_links_are_followed_inside_the_root(tree):
    tree.file("/real/lib/file", "here")
    tree.link("/abs", "/real")
    tree.link("/rel", "real/../real/./lib")
    tree.link("/loop", "loop")
    tree.link("/inside", str(tree.root) + "/real")
    look = host(tree)
    assert look.resolve("/abs/lib/file") == look.resolve("/rel/file") == "/real/lib/file"
    assert look.resolve("/inside/lib") == "/real/lib"
    assert look.resolve("/") == look.resolve("/abs/../..") == "/"
    assert look.resolve("/loop") == "/loop"
    assert look.text("/abs/lib/file") == "here"
    assert look.text("/none") is None and look.list("/none") == [] and look.data("/none") == b""
    assert look.shown(str(tree.root)) == "/"


def test_the_root_must_exist():
    with pytest.raises(probe.ProbeError, match="not a folder"):
        probe.Host({"BIGSCREEN_PROBE_ROOT": "/no/such/folder"})
    err = io.StringIO()
    with redirect_stderr(err):
        assert probe.main([], {"BIGSCREEN_PROBE_ROOT": "/no/such/folder"}) == 2
    assert "not a folder" in err.getvalue()


def test_a_slow_or_broken_tool_is_a_missing_answer(tree, monkeypatch):
    monkeypatch.setattr(probe, "TIMEOUT", 0.2)
    tree.file("/usr/bin/slow", "#!/bin/sh\nexec sleep 5\n", 0o755)
    tree.file("/usr/bin/garbled", "\x7fnot a program", 0o755)
    tree.file("/usr/bin/data", "", 0o644)
    look = host(tree)
    assert look.run(["slow"]) is None
    assert look.run(["garbled"]) is None or look.said("garbled") is None
    assert look.run(["data"]) is None
    assert look.said("missing") is None
    assert look.errors[0] == "slow: TimeoutExpired"


def test_nothing_under_a_root_is_ever_run(tree):
    """Another system's files are data: every program in the tree would leave a mark."""
    environ = platforms.neon(tree.root)
    ran = tree.at("/ran")
    for path in list(tree.root.rglob("*")):
        if path.is_file() and not path.is_symlink() and path.read_bytes()[:2] == b"#!":
            path.write_text(f'#!/bin/sh\necho "$0" >>"{ran}"\n')
    report = probe.report({**environ, "QTPATHS": "/usr/bin/qtpaths6"})
    assert not ran.exists()
    assert report["context"]["errors"] == []
    # What the files alone say is still there.
    found = report["facts"]
    assert probe.value(found, "qt.runtime_version") == "6.12.0"
    assert probe.value(found, "kde.bigscreen.installed") is True
    assert probe.value(found, "packaging.primary") == "apt"
    assert probe.value(found, "flatpak.version") is None
    assert probe.Host(environ).run(["dpkg", "-S", "/x"]) is None
    # The marks do work.
    platforms.report(environ, "flatpak")
    assert "/usr/bin/flatpak" in ran.read_text()


def test_tools_open_no_window_and_speak_english(tree):
    tree.file(
        "/usr/bin/env-of", '#!/bin/sh\necho "$LC_ALL $QT_QPA_PLATFORM ${LANGUAGE-unset} $EXTRA"\n', 0o755
    )
    look = host(tree, LANGUAGE="de")
    assert look.run(["env-of"], EXTRA="x")[1] == "C offscreen unset x\n"


# Library folders.


def test_the_loader_cache_is_read_directly(tree):
    paths = ["/lib/a/libx.so.1", "/opt/b/liby.so.2", "/lib/a/libz.so"]
    for order in "<>":
        for old in (False, True):
            tree.file("/etc/ld.so.cache", platforms.loader_cache(paths, order, old))
            look = host(tree)
            assert look.cached() == {"libx.so.1": [paths[0]], "liby.so.2": [paths[1]], "libz.so": [paths[2]]}
            assert look.library_folders() == []
    tree.file("/etc/ld.so.cache", "ld.so-1.7.0 only the old format")
    assert host(tree).cached() == {}
    tree.file("/etc/ld.so.cache", platforms.loader_cache(paths)[:60])
    look = host(tree)
    assert look.cached() == {}
    assert look.errors == ["/etc/ld.so.cache: garbled"]


def test_the_loaders_cache_decides_which_copy_is_loaded(tree):
    """CMake's default prefix beside the packaged copy: ldconfig lists /usr/local/lib first, and
    the packaged folder is only the first one of the whole cache."""
    libs = "/usr/lib/x86_64-linux-gnu"
    platforms.neon(tree.root)
    tree.library("/usr/local/lib", "libQt6Core.so.6", "6.13.0", defines=["Qt_6", "Qt_6.13"])
    cached = [
        f"{libs}/liba.so.1",
        f"{libs}/glibc-hwcaps/x86-64-v3/libQt6Core.so.6",
        "/usr/local/lib/libQt6Core.so.6",
        f"{libs}/libQt6Core.so.6",
        "/usr/local/lib/libkwin.so.6",
    ]
    tree.library(f"{libs}/glibc-hwcaps/x86-64-v3", "libQt6Core.so.6", "6.12.0")
    tree.file("/etc/ld.so.cache", platforms.loader_cache(cached))
    look = host(tree)
    assert look.library_folders()[0] == libs
    assert look.library("libQt6Core.so.6") == "/usr/local/lib/libQt6Core.so.6"
    assert look.library_version("libQt6Core.so.6")["value"] == "6.13.0"
    # Named in the cache and gone since: another copy is found all the same.
    assert look.library("libkwin.so.6") == f"{libs}/libkwin.so.6"
    # The environment comes before the cache, and named folders replace it.
    assert host(tree, LD_LIBRARY_PATH=libs).library("libQt6Core.so.6") == f"{libs}/libQt6Core.so.6"
    alone = host(tree, BIGSCREEN_SUITE_LIBDIRS=libs)
    assert alone.library("libQt6Core.so.6") == f"{libs}/libQt6Core.so.6"
    assert facts(tree, "libraries")["libraries"]["search_path"]["confidence"] == "derived"


def test_a_programs_own_folder_may_have_any_name():
    odd = "/opt/a\\1b\\g<x>"
    assert probe.from_origin(["$ORIGIN/../lib", "${ORIGIN}", "/x"], odd) == [odd + "/../lib", odd, "/x"]


def test_musl_folders_come_from_its_path_file(tree):
    tree.file("/usr/bin/python3", elf(interpreter=MUSL), 0o755)
    tree.folder("/lib", "/usr/local/lib", "/usr/lib", "/opt/libs")
    assert host(tree).library_folders()[:2] == ["/lib", "/usr/local/lib"]
    tree.file("/etc/ld-musl-x86_64.path", "/opt/libs\n/usr/lib:relative")
    assert host(tree).library_folders()[:2] == ["/opt/libs", "/usr/lib"]


def test_a_library_for_another_architecture_is_passed_over(tree):
    tree.file("/usr/bin/python3", elf(), 0o755)
    tree.file("/usr/lib64/libx.so.1", elf(machine=3, bits=32))
    assert host(tree).library("libx.so.1") is None
    tree.file("/usr/lib/libx.so.1", elf())
    assert host(tree).library("libx.so.1") == "/usr/lib/libx.so.1"


def test_named_library_folders_replace_all_others(tree):
    tree.folder("/usr/lib")
    assert host(tree, BIGSCREEN_SUITE_LIBDIRS="/a::/b").library_folders() == ["/a", "/b"]
    assert probe.Host(platforms.environment(tree), ()).library_folders() == []
    found = facts(tree, "libraries", BIGSCREEN_SUITE_LIBDIRS="/a")
    assert found["libraries"]["search_path"]["source"] == "BIGSCREEN_SUITE_LIBDIRS"


@pytest.mark.parametrize(
    ("links", "libc", "expected"),
    [
        ({}, "/usr/lib/x86_64-linux-gnu/libc.so.6", "lib/x86_64-linux-gnu"),
        ({}, "/usr/lib64/libc.so.6", "lib64"),
        ({"/usr/lib64": "lib"}, "/usr/lib/libc.so.6", "lib"),
        ({}, "/usr/lib/libc.so", "lib"),
    ],
)
def test_the_folder_a_build_here_uses(tree, links, libc, expected):
    tree.file("/usr/bin/python3", elf(), 0o755)
    for path, target in links.items():
        tree.link(path, target)
    tree.file(libc)
    assert host(tree).install_libdir() == expected


def test_a_library_without_a_version_in_its_name(tree):
    tree.file("/usr/lib/libQt6Core.so.6", elf(defines=["Qt_6", "Qt_6.9", "Qt_6.12"]))
    found = host(tree).library_version("libQt6Core.so.6")
    assert (found["value"], found["confidence"]) == ("6.12", "derived")
    tree.file("/usr/lib/libkwin.so.6", elf())
    assert "carries no version" in host(tree).library_version("libkwin.so.6")["note"]
    assert host(tree).library_version("libnone.so.1")["note"] == "libnone.so.1 was not found"


# Qt and KDE.


def test_an_older_qt_first_on_path_is_passed_over(tree):
    platforms.qtpaths(tree, "/usr/bin/qtpaths", "/usr/lib/qt5/qml", "/usr/lib", qt="5.15.2")
    platforms.qtpaths(tree, "/opt/qt/bin/qtpaths", "/opt/qt/qml", "/opt/qt/lib", "/opt/qt")
    look = host(tree)
    assert look.qt_queries() == ({}, "")
    look = host(tree, QT_ROOT_DIR="/opt/qt")
    assert look.qt_queries()[1] == "/opt/qt/bin/qtpaths"


def test_disagreeing_qt_versions_are_reported_as_such(tree):
    tree.library("/usr/lib", "libQt6Core.so.6", "6.12.0")
    platforms.qtpaths(tree, "/usr/bin/qtpaths6", "/usr/lib/qt6/qml", "/usr/lib", qt="6.11.1")
    found = facts(tree, "qt")["qt"]["runtime_version"]
    assert (found["value"], found["confidence"]) == ("6.12.0", "ambiguous")
    assert found["alternatives"] == ["6.11.1: /usr/bin/qtpaths6"]


@pytest.mark.parametrize("libdir", ["lib/x86_64-linux-gnu", "lib64", "lib"])
def test_the_private_build_is_found_in_every_layout(tree, libdir):
    qml = f"/home/tv/.local/share/bigscreen-suite/bigscreen-ui/{libdir}/qml"
    platforms.module(tree, qml, "org.kde.bigscreen.ui", "0.1.0", platforms.qt_note(6, 11))
    tree.file(f"{qml}/org/kde/bigscreen/ui/BUILD-INFO", "commit=abc\nqt=6.11.1\nodd line\n")
    found = facts(tree, "qt")["qt"]["modules"]["org_kde_bigscreen_ui"]
    assert found["folder"]["value"] == f"{qml}/org/kde/bigscreen/ui"
    assert (found["built_for"]["value"], found["commit"]["value"]) == ("6.11.1", "abc")


def test_programs_are_asked_only_when_no_library_says(tree):
    tree.tool("/usr/bin/plasmashell", {"--version": "plasmashell 6.4.5"})
    tree.tool("/usr/bin/kwin_wayland", {"--version": "kwin 5.27.11"})
    found = facts(tree, "kde,compositor")
    assert found["kde"]["plasma"]["version"]["value"] == "6.4.5"
    assert found["compositor"]["layer_shell"]["value"] is True
    assert found["compositor"]["idle_notify"]["value"] is False


def test_pieces_of_bigscreen_are_not_bigscreen(tree):
    platforms.bigscreen(tree)
    tree.remove("/usr/bin/plasma-bigscreen-wayland")
    found = facts(tree, "kde,session")
    assert found["kde"]["bigscreen"]["installed"]["value"] is False
    assert found["kde"]["bigscreen"]["installed"]["note"] == "incomplete: no program"
    assert found["session"]["state"]["value"] == "not-installed"
    # A session file that names its program without a folder.
    session = "/usr/share/wayland-sessions/plasma-bigscreen-wayland.desktop"
    tree.file(session, "[Desktop Entry]\nExec=plasma-bigscreen-wayland --x\n")
    tree.tool("/usr/bin/plasma-bigscreen-wayland")
    assert facts(tree, "kde")["kde"]["bigscreen"]["installed"]["value"] is True


def test_session_states(tree):
    def state(**environ):
        return facts(tree, "session", **environ)["session"]["state"]

    platforms.bigscreen(tree)
    assert state()["confidence"] == "unknown"
    # What a session left behind in the user manager counts only while its display exists.
    old = {**platforms.MARKERS, "WAYLAND_DISPLAY": "wayland-9"}
    platforms.systemd(tree, old)
    assert state()["value"] == "bigscreen-installed"
    tree.file("/run/user/1000/wayland-9")
    assert state()["value"] == "bigscreen-running"
    platforms.systemd(tree)
    assert state(WAYLAND_DISPLAY="/run/user/1000/wayland-9")["value"] == "other-session-running"
    live = facts(tree, "session", WAYLAND_DISPLAY="wayland-9", **platforms.MARKERS)["session"]
    assert (live["state"]["value"], live["in_session"]["value"]) == ("bigscreen-running", True)


def test_a_process_that_ends_while_it_is_looked_at(tree, monkeypatch):
    tree.process(5, "a")
    tree.process(6, "b")
    real = os.stat

    def gone(path, *args, **kwargs):
        if str(path).endswith("/proc/5"):
            raise FileNotFoundError(path)
        return real(path, *args, **kwargs)

    look = host(tree)
    monkeypatch.setattr(probe.os, "stat", gone)
    assert look.processes() == {"6": "b"}


# D-Bus.


def test_the_bus_must_answer():
    with tempfile.TemporaryDirectory(prefix="probe-", dir="/tmp") as folder:
        tree = Tree(Path(folder).resolve())
        path = "/run/user/1000/bus"
        with platforms.session_bus(tree):
            named = f"unix:abstract=/nobody,guid=1;unix:path={path},guid=1"
            assert facts(tree, "dbus")["dbus"]["reachable"]["value"] is True
            found = facts(tree, "dbus", DBUS_SESSION_BUS_ADDRESS=named)["dbus"]
            assert (found["session_bus"]["value"], found["reachable"]["value"]) == ("@/nobody", False)
            found = facts(tree, "dbus", DBUS_SESSION_BUS_ADDRESS=f"unix:guid=1,path={path}")["dbus"]
            assert found["reachable"]["value"] is True
        with platforms.session_bus(tree, answer=b"REJECTED\r\n"):
            assert facts(tree, "dbus")["dbus"]["reachable"]["value"] is False
        tree.file(path)
        assert facts(tree, "dbus")["dbus"]["reachable"]["value"] is False
        tree.remove(path)
        assert facts(tree, "dbus")["dbus"]["reachable"]["confidence"] == "unknown"


# Devices, packages, services.


def test_uinput_and_how_it_is_open(tree, monkeypatch):
    def uinput(**environ):
        return facts(tree, "input", **environ)["input"]["uinput"]

    assert (uinput()["node"]["value"], uinput()["via"]["value"]) == (False, "none")
    tree.file("/dev/uinput", "", 0o660)
    assert uinput()["via"]["value"] == "owner"
    tree.file("/etc/group", f"root:x:0:\nbuttons:x:{tree.at('/dev/uinput').stat().st_gid}:tv\n")
    uid = os.getuid()
    monkeypatch.setattr(probe.os, "getuid", lambda: uid + 1)
    monkeypatch.setattr(probe.os, "getgroups", lambda: [tree.at("/dev/uinput").stat().st_gid])
    assert uinput()["via"]["value"] == "group:buttons"
    tree.at("/dev/uinput").chmod(0o600)
    assert uinput()["via"]["value"] == "acl"
    monkeypatch.setattr(probe.os, "access", lambda path, mode: False)
    assert uinput(BIGSCREEN_REMOTE_UINPUT=str(tree.at("/dev/uinput")))["writable"]["value"] is False


def test_uinput_rules(tree):
    def grants():
        return facts(tree, "input")["input"]["uinput"]["rule_grants"]["value"]

    tree.file("/lib/udev/rules.d/50-a.rules", 'KERNEL=="uinput", MODE="0660"\n')
    assert grants() is None
    tree.file("/etc/udev/rules.d/60-b.rules", 'KERNEL=="uinput", GROUP="input"\n')
    assert grants() == "group:input"


def test_groups_are_this_users_own_without_the_stand_in(tree):
    environ = platforms.environment(tree)
    del environ["BIGSCREEN_REMOTE_GROUPS"]
    assert probe.report(environ, "input")["facts"]["input"]["groups"]["value"]


def test_cec_through_the_kernel(tree):
    tree.file("/dev/cec0", "", 0o660)
    assert facts(tree, "cec")["cec"]["usable"]["value"] is False
    tree.tools("/usr/bin", "cec-ctl")
    found = facts(tree, "cec")["cec"]
    assert (found["usable"]["value"], found["kernel_adapters"]["value"]) == (True, ["/dev/cec0"])


def test_wheel_tags():
    assert probe._wheel_platforms("x86_64", "glibc", "2.6") == [
        "manylinux_2_6_x86_64",
        "manylinux_2_5_x86_64",
    ]
    assert probe._wheel_platforms("i386", "musl", "1.1") == ["musllinux_1_1_i686", "musllinux_1_0_i686"]
    assert probe._wheel_platforms("x86_64", "glibc", None) is None
    assert probe._wheel_platforms("x86_64", "other", "1.2") is None


@pytest.mark.parametrize(
    ("paths", "programs", "expected"),
    [
        (["/etc/guix/channels.scm"], [], "guix-system"),
        (["/run/ostree-booted"], ["rpm-ostree"], "ostree"),
        (["/run/ostree-booted"], ["rpm-ostree", "bootc"], "ostree"),
        (["/run/ostree-booted"], ["bootc", "dnf"], "bootc"),
        ([], ["transactional-update", "zypper"], "transactional"),
        (["/usr/x"], [], "mutable"),
    ],
)
def test_kinds_of_system(tree, paths, programs, expected):
    tree.folder("/usr")
    for path in paths:
        tree.file(path)
    tree.tools("/usr/bin", *programs)
    assert facts(tree, "packaging")["packaging"]["system_kind"]["value"] == expected


def test_a_read_only_usr_is_an_image(tree, monkeypatch):
    tree.folder("/usr", "/etc")
    monkeypatch.setattr(probe, "_flag", lambda host, path, bit: path != "/etc")
    found = facts(tree, "packaging")["packaging"]
    assert found["system_kind"]["value"] == "image"
    assert (found["usr_writable"]["value"], found["etc_writable"]["value"]) == (False, True)


def test_without_usr_the_kind_is_unknown(tree):
    assert facts(tree, "packaging")["packaging"]["system_kind"]["confidence"] == "unknown"


def test_who_bigscreen_came_from(tree):
    def primary():
        found = facts(tree, "packaging")["packaging"]["primary"]
        return found["value"], found["confidence"]

    assert primary() == (None, "unknown")
    tree.tools("/usr/bin", "apt")
    assert primary() == ("apt", "derived")
    platforms.bigscreen(tree)
    # apt is there and dpkg, which could tell, is not.
    assert primary() == ("apt", "derived")
    tree.tools("/usr/bin", "dpkg")
    assert primary() == ("source", "derived")
    for store, name in (("/nix/store/x", "nix"), ("/gnu/store/x", "guix")):
        session = "/usr/share/wayland-sessions/plasma-bigscreen-wayland.desktop"
        tree.remove(session)
        tree.file(f"{store}/s.desktop", "[Desktop Entry]\n")
        tree.link(session, f"{store}/s.desktop")
        assert primary() == (name, "exact")


def test_the_systems_own_package_manager_stays_known(tree):
    """A Bigscreen nobody packaged, on a system that has two package managers."""

    def named():
        found = facts(tree, "packaging")["packaging"]
        return found["primary"]["value"], found["base"]["value"]

    tree.file("/usr/bin/python3.15", elf(), 0o755)
    tree.link("/usr/bin/python3", "python3.15")
    platforms.bigscreen(tree, "/usr/local")
    tree.tools("/usr/bin", "apt", "dnf", "dpkg")
    tree.tool("/usr/bin/rpm", {"-qf /usr/bin/python3.15": "python3-3.15.3-1.fc45.x86_64"})
    assert named() == ("source", "dnf")
    # Neither knows python3: the first one found.
    tree.tools("/usr/bin", "rpm")
    assert named() == ("source", "apt")


def test_what_this_systems_python_still_has(tree):
    """Read from its own standard library: not from the version, and not from another Python's."""

    def found():
        return facts(tree, "python")["python"]["typing"]["no_type_check_decorator"]

    platforms.python(tree, "3.15", GLIBC)
    tree.file("/usr/lib/python3.14/typing.py", "def no_type_check_decorator(decorator): ...\n")
    assert (found()["value"], found()["confidence"]) == (False, "exact")
    tree.file("/usr/lib/python3.15/typing.py", "x = 1\ndef no_type_check_decorator(decorator): ...\n")
    assert found()["value"] is True
    tree.remove("/usr/lib/python3.15/typing.py")
    assert found()["value"] is None


def test_debians_own_package_names(tree):
    tree.tools("/usr/bin", "apt")
    tree.file("/var/lib/dpkg/status", "Package: libkf6coreaddons6\n")
    assert facts(tree, "packaging")["packaging"]["deb_names"]["value"] == "deb-debian"


def test_service_managers(tree):
    def init():
        found = facts(tree, "init")["init"]
        return found["system"]["value"], found["user_manager"]["value"], found["timers"]["value"]

    assert init() == (None, "none", "none")
    tree.file("/proc/1/comm", "busybox\n")
    tree.tool("/usr/bin/dinitctl", {"--user list": "[+] boot"})
    assert init() == ("busybox", "dinit", "none")
    tree.remove("/usr/bin/dinitctl")
    # systemd runs, and does not answer this login.
    tree.folder("/run/systemd/system")
    tree.tools("/usr/bin", "systemctl")
    assert init() == ("systemd", None, None)


def test_flatpak_and_its_remotes(tree):
    tree.tool("/usr/bin/flatpak", {"remotes --columns=name,url": "x\thttps://example.org/dl.flathub.org/"})
    tree.folder("/home/tv/.local/share/flatpak/repo")
    found = facts(tree, "flatpak")["flatpak"]
    assert (found["flathub"]["value"], found["user_ok"]["value"], found["version"]["value"]) == (
        False,
        False,
        None,
    )
    tree.remove("/usr/bin/flatpak")
    found = facts(tree, "flatpak")["flatpak"]
    assert (found["installed"]["value"], found["user_ok"]["confidence"]) == (False, "unknown")


def test_flatpak_is_not_made_to_write_a_persons_first_folders(tree):
    flathub = "flathub\thttps://dl.flathub.org/repo/"
    tree.tool("/usr/bin/flatpak", {"remotes --system --columns=name,url": flathub})
    found = facts(tree, "flatpak")["flatpak"]
    assert found["flathub"]["value"] is True
    assert (found["user_ok"]["value"], found["user_ok"]["note"]) == (None, "never used by you")


def test_selinux_states(tree):
    tree.file("/sys/fs/selinux/enforce", "1")
    found = facts(tree, "security")["security"]
    assert (found["selinux"]["value"], found["selinux_exec"]["value"]) == ("enforcing", None)
    tree.file("/sys/fs/selinux/enforce", "0")
    assert facts(tree, "security")["security"]["selinux"]["value"] == "permissive"


def test_a_c_library_nobody_knows(tree):
    tree.file("/usr/bin/python3", elf(interpreter="/libexec/ld-elf.so.1"), 0o755)
    tree.file("/lib/ld-linux-x86-64.so.2")
    found = facts(tree, "libc,python")
    assert (found["libc"]["kind"]["value"], found["libc"]["version"]["value"]) == ("other", None)
    assert found["libc"]["compat_layers"]["value"] == ["glibc"]
    # An empty system: no program to read at all.
    tree.remove("/usr/bin/python3")
    assert facts(tree, "libc,cpu")["libc"]["kind"]["confidence"] == "unknown"


def test_two_versions_in_musls_loader_are_none(tree):
    tree.file("/usr/bin/python3", elf(interpreter=MUSL), 0o755)
    tree.file(MUSL, elf(tail=b"\x001.2.5\x001.2.6\0"), 0o755)
    assert facts(tree, "libc")["libc"]["version"]["value"] is None


# This computer itself: whatever it is, it has an answer and changes nothing.


def test_this_computer():
    report = probe.report({"HOME": "/", "PATH": os.environ["PATH"]})
    assert report["context"]["root_override"] is None
    assert not [e for e in report["context"]["errors"] if "Error: " in e]
    assert probe.value(report["facts"], "python.version") == sys.version.split()[0]
    has = hasattr(typing, "no_type_check_decorator")
    assert probe.value(report["facts"], "python.typing.no_type_check_decorator") is has


def test_musl_says_its_version_itself(tmp_path, monkeypatch):
    loader = tmp_path / "ld-musl-x86_64.so.1"
    loader.write_text("#!/bin/sh\nprintf 'musl libc (x86_64)\\nVersion 1.2.6\\n' >&2\nexit 1\n")
    loader.chmod(0o755)
    live = probe.Host({"PATH": ""})
    assert probe._musl_version(live, str(loader))["value"] == "1.2.6"
    loader.write_text("")
    assert probe._musl_version(live, str(loader))["value"] is None


def test_glibc_and_the_kernel_can_disagree_with_the_files(monkeypatch):
    def nothing(name):
        raise ValueError(name)

    monkeypatch.setattr(probe.os, "confstr", nothing)
    probe._glibc_version(probe.Host({"PATH": ""}, []), "/none")


# Programs made elsewhere.


@pytest.fixture
def glibc(tree) -> Tree:
    platforms.neon(tree.root)
    return tree


def why(tree: Tree, **content) -> list[str]:
    tree.file("/opt/app/bin/program", elf(**content), 0o755)
    return [code for code, _ in probe.incompatibilities(host(tree), "/opt/app/bin/program")]


def test_a_program_that_fits(glibc):
    needs = {"libQt6Core.so.6": ["Qt_6", "Qt_6_PRIVATE_API"], "libc.so.6": ["GLIBC_2.39"]}
    assert why(glibc, interpreter=GLIBC, needed=list(needs), requires=needs) == []
    glibc.file("/opt/app/lib/libown.so.1", elf())
    assert why(glibc, interpreter=GLIBC, needed=["libown.so.1"], runpath="$ORIGIN/../lib") == []
    glibc.file("/opt/app/script", "#!/bin/sh\n", 0o755)
    assert probe.incompatibilities(host(glibc), "/opt/app/script") == []


@pytest.mark.parametrize(
    ("content", "code"),
    [
        ({"machine": 183}, "binary.machine-mismatch"),
        ({"interpreter": MUSL}, "binary.libc-mismatch"),
        ({"interpreter": "/lib/ld-linux.so.9"}, "binary.loader-missing"),
        ({"needed": ["libnew.so.7"]}, "binary.library-missing"),
        ({"needed": ["libc.so.6"], "requires": {"libc.so.6": ["GLIBC_2.41"]}}, "binary.version-missing"),
        (
            {"needed": ["libQt6Core.so.6"], "requires": {"libQt6Core.so.6": ["Qt_6.11_PRIVATE_API"]}},
            "qt.private-api-tag",
        ),
    ],
)
def test_why_a_program_cannot_run_here(glibc, content, code):
    assert why(glibc, **content) == [code]


def test_a_damaged_program_and_a_system_that_cannot_be_read(glibc):
    glibc.file("/opt/cut", elf()[:20])
    assert probe.incompatibilities(host(glibc), "/opt/cut")[0][0] == "binary.unreadable"
    glibc.remove("/usr/bin/python3")
    glibc.file("/usr/bin/python3", "#!/bin/sh\n", 0o755)
    assert why(glibc) == ["binary.system-unknown"]


# The report and the command.


def test_a_surprise_in_one_section_leaves_the_others(tree, monkeypatch):
    def fails(host):
        raise RuntimeError("surprise")

    monkeypatch.setitem(probe.SECTIONS, "qt", fails)
    report = platforms.report(platforms.environment(tree), "qt,security")
    assert report["facts"]["qt"] == {}
    assert report["context"]["errors"] == ["qt: RuntimeError: surprise"]
    assert probe.value(report["facts"], "security.selinux") == "disabled"
    assert probe.describe(report)[-1] == "error: qt: RuntimeError: surprise"


def test_the_commands_output(tree):
    platforms.fedora(tree.root)
    environ = platforms.environment(tree)
    lines = []
    assert probe.main(["--json", "--only", "libc, python"], environ, lines.append) == 0
    report = json.loads("\n".join(lines))
    assert list(report["facts"]) == ["libc", "python"]
    lines.clear()
    assert probe.main(["--only=python,packaging,kde,cec,cpu"], environ, lines.append) == 0
    text = "\n".join(lines)
    assert "python.wheel_platforms: manylinux_2_42_x86_64, " in text and "and 30 more  (derived)" in text
    assert "python.venv: yes" in text
    assert "python.version: 3.15  (derived; from the file's name)" in text
    assert "cec.kernel_adapters: none" in text
    assert "cpu.features: unknown" in text


def test_sections_nobody_knows_are_refused():
    err = io.StringIO()
    with redirect_stderr(err):
        assert probe.main(["--only", "cpu,colour"], {}) == 2
    assert "unknown section 'colour'; choose from cpu, libc" in err.getvalue()


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("not json", "BIGSCREEN_PROBE_FACTS"),
        ('{"schema": 2, "facts": {}}', "schema 2 is not 1"),
        ("[]", "FACTS"),
        ('{"schema": 1, "facts": []}', "not a report"),
        ('{"schema": 1, "facts": {"cpu": 5}}', "not a report"),
        ('{"schema": 1, "facts": {"cpu": null}}', "not a report"),
        ('{"schema": 1, "facts": {"cpu": {"machine": "x"}}}', "not a report"),
        ('{"schema": 1, "facts": {"cpu": {"machine": {"value": 1, "confidence": []}}}}', "not a report"),
        (
            '{"schema": 1, "facts": {"cpu": {"m": {"value": 1, "confidence": "exact", "alternatives": 5}}}}',
            "not a report",
        ),
        ('{"schema": 1, "facts": {}, "context": 5}', "FACTS"),
        ('{"schema": 1, "facts": {}, "context": {"errors": 5}}', "not a report"),
    ],
)
def test_a_recorded_report_instead_of_looking(tmp_path, text, message):
    path = tmp_path / "facts.json"
    cpu = {"machine": probe.fact("x86_64")}
    path.write_text(json.dumps({"schema": 1, "facts": {"cpu": cpu, "libc": {}}}))
    environ = {"BIGSCREEN_PROBE_FACTS": str(path)}
    assert probe.report(environ, "cpu,qt")["facts"] == {"cpu": cpu}
    lines = []
    assert probe.main(["--only=cpu"], environ, lines.append) == 0
    assert lines == ["cpu.machine: x86_64"]
    path.write_text(text)
    with pytest.raises(probe.ProbeError, match=message):
        probe.report(environ)
    with redirect_stderr(io.StringIO()):
        assert probe.main([], environ) == 2


def test_the_file_runs_by_itself_and_writes_nothing(tree):
    platforms.unknown(tree.root)

    def everything():
        return sorted(
            (str(p), p.lstat().st_mtime_ns, stat.S_IMODE(p.lstat().st_mode)) for p in tree.root.rglob("*")
        )

    environ = platforms.environment(tree)
    environ.update({k: v for k, v in os.environ.items() if k.startswith("COVERAGE_")})
    before = everything()
    done = subprocess.run(
        [sys.executable, "-I", str(SOURCE), "--json"], env=environ, capture_output=True, text=True, check=True
    )
    assert json.loads(done.stdout)["context"]["root_override"] == str(tree.root)
    assert everything() == before
