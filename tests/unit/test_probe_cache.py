"""`--cache`: what the probe keeps between two runs, and what makes it look again."""

import json
import os
import stat

import pytest

from bigscreen_suite import probe
from tests.fixtures import platforms
from tests.fixtures.platforms import Tree


@pytest.fixture
def neon(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    environ = platforms.neon(root.resolve())
    tree = Tree(root.resolve())
    tree.file("/proc/sys/kernel/random/boot_id", "first\n")
    return tree, environ, tmp_path / "cache/probe.json"


def ask(neon, only=None, **environ) -> dict:
    _, base, cache = neon
    return probe.report({**base, **environ}, only, make=platforms.Asked, cache=str(cache))


def cached(report) -> set[str]:
    return set(report["context"]["cached"])


KEPT = set(probe.SECTIONS) - set(probe.LIVE)


def test_the_second_run_takes_what_cannot_have_changed(neon):
    first, second = ask(neon), ask(neon)
    assert cached(first) == set()
    assert cached(second) == KEPT
    assert second["facts"] == first["facts"]
    assert stat.S_IMODE(neon[2].stat().st_mode) == 0o600
    assert [path.name for path in neon[2].parent.iterdir()] == ["probe.json"]


def test_sections_are_added_to_it(neon):
    ask(neon, "cpu")
    assert cached(ask(neon, "cpu,qt,session")) == {"cpu"}
    assert cached(ask(neon, "cpu,qt,session")) == {"cpu", "qt"}


def test_what_is_running_is_always_asked(neon):
    ask(neon)
    neon[0].tool("/usr/bin/systemctl")
    neon[0].remove("/run/user/1000/wayland-1")
    found = ask(neon)
    assert probe.value(found["facts"], "init.user_manager") is None
    assert probe.value(found["facts"], "session.state") != "running"


def _upgrade_qt(tree):
    libs = "/usr/lib/x86_64-linux-gnu"
    tree.remove(f"{libs}/libQt6Core.so.6")
    tree.remove(f"{libs}/libQt6Core.so.6.12.0")
    tree.library(libs, "libQt6Core.so.6", "6.13.0", defines=["Qt_6", "Qt_6.13"])


STALE = {
    "restarted": lambda tree: tree.file("/proc/sys/kernel/random/boot_id", "second\n"),
    "packages": lambda tree: tree.file("/var/lib/dpkg/status", "Package: another\n"),
    "qt": _upgrade_qt,
    "a program came": lambda tree: tree.tool("/usr/bin/new-program"),
    "a program went": lambda tree: tree.remove("/usr/bin/cmake"),
    "bigscreen went": lambda tree: tree.remove(
        "/usr/share/wayland-sessions/plasma-bigscreen-wayland.desktop"
    ),
    "os-release": lambda tree: platforms.os_release(tree, ID="neon", VERSION_ID="26.04"),
}


@pytest.mark.parametrize("change", STALE.values(), ids=STALE)
def test_a_stale_cache_is_not_used(neon, change):
    ask(neon)
    change(neon[0])
    found = ask(neon)
    assert cached(found) == set()
    assert found["facts"] == platforms.report(neon[1])["facts"]
    assert cached(ask(neon)) == KEPT, "and it is kept anew"


def test_another_environment_or_probe_does_not_use_it(neon, monkeypatch):
    ask(neon)
    assert cached(ask(neon, LD_LIBRARY_PATH="/opt/lib")) == set()
    ask(neon)
    assert cached(ask(neon, PWD="/elsewhere", SHLVL="3")) == KEPT
    monkeypatch.setattr(probe, "PROBE_VERSION", "99")
    assert cached(ask(neon)) == set()


@pytest.mark.parametrize(
    "text", ["", "{", "[]", '{"key": "x"}', "[" * 100_000, '{"key": "KEY", "facts": {"cpu": 3}}']
)
def test_a_garbled_cache_is_replaced(neon, text):
    ask(neon)
    key = json.loads(neon[2].read_text())["key"]
    neon[2].write_text(text.replace("KEY", key))
    assert cached(ask(neon)) == set()
    assert cached(ask(neon)) == KEPT


def test_a_report_with_an_error_is_not_kept(neon, monkeypatch):
    monkeypatch.setitem(probe.SECTIONS, "cpu", lambda host: 1 / 0)
    assert ask(neon)["context"]["errors"]
    assert not neon[2].exists()


def test_a_folder_that_cannot_be_written_is_no_failure(neon):
    neon[2].parent.write_text("a file")
    assert ask(neon)["context"]["errors"] == []


def test_the_command(neon, capsys, tmp_path):
    environ = {**neon[1], "XDG_CACHE_HOME": str(tmp_path / "xdg")}
    assert probe.main(["--json", "--only=cpu", "--cache"], environ) == 0
    assert (tmp_path / "xdg/bigscreen-suite/probe.json").exists()
    named = tmp_path / "named.json"
    assert probe.main(["--json", "--only=cpu", f"--cache={named}"], environ) == 0
    capsys.readouterr()
    assert probe.main(["--json", "--only=cpu", f"--cache={named}"], environ) == 0
    assert json.loads(capsys.readouterr().out)["context"]["cached"] == ["cpu"]
    assert probe.cache_file({"HOME": "/home/tv", "XDG_CACHE_HOME": "relative"}) == (
        "/home/tv/.cache/bigscreen-suite/probe.json"
    )
    assert os.path.isabs(str(named))


def test_the_folder_a_runsvdir_watches(tmp_path):
    tree = Tree(tmp_path.resolve())
    environ = platforms.environment(tree)
    tree.process(700, "runsvdir")
    assert probe.value(platforms.report(environ, "init")["facts"], "init.service_dir") is None
    tree.file("/proc/700/cmdline", "runsvdir\0-P\0/home/tv/service\0log: ....\0")
    facts = platforms.report(environ, "init")["facts"]
    assert probe.value(facts, "init.service_dir") == "/home/tv/service"
    assert probe.value(facts, "init.user_manager") == "runit"
    tree.file("/proc/700/cmdline", "runsvdir\0relative\0")
    assert probe.value(platforms.report(environ, "init")["facts"], "init.service_dir") is None
