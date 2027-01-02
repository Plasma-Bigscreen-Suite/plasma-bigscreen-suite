"""The backends (docs/contracts.md, section 19), through the commands: real programs under the
supervisor, and under stand-ins for runit's and dinit's tools that start them for real."""

import dataclasses
import json
import os
import shutil
import signal
import sys
from pathlib import Path

import pytest

from bigscreen_suite import cli, install, manage, probe, services, state, versions
from bigscreen_suite.components import BY_KEY
from bigscreen_suite.context import Context
from bigscreen_suite.services import session as sessions_module
from bigscreen_suite.services import spec as specs
from bigscreen_suite.services import stored, supervisor
from bigscreen_suite.services.stored import Stored
from tests.component.suite_support import television
from tests.fixtures import platforms, releases, sessions

ROOT = Path(__file__).resolve().parents[2]
INIT = {
    "xdg-supervisor": {"system": "openrc", "user_manager": "none", "autostart": True},
    "runit-user": {"system": "runit", "user_manager": "runit", "autostart": True},
    "dinit-user": {"system": "dinit", "user_manager": "dinit", "autostart": True},
    "systemd-user": {
        "system": "systemd",
        "user_manager": "systemd",
        "autostart": True,
        "timers": "systemd-timer",
    },
    "none": {"system": "sh", "user_manager": "none", "autostart": False},
}
OTHERS = ["xdg-supervisor", "runit-user", "dinit-user"]


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(Stored, "settle", 0.6)


@pytest.fixture
def tv(release_server):
    """A television in a short folder with a running session and the suite's command in place."""
    with sessions.short_folder() as root:
        tv = television(root, release_server, publish=False)
        tv.env["PATH"] = f"{Path(sys.executable).parent}{os.pathsep}{tv.env['PATH']}"
        tv.env["WAYLAND_DISPLAY"] = "wayland-0"
        tv.env["STUB_RUNIT"] = str(root / "service")
        (root / "service").mkdir()
        # The command as `place` leaves it, but reading this checkout, which coverage watches.
        _place(tv)
        tv.session = sessions.Session(tv.env)
        tv.session.login()
        tv.release = lambda version, portable=True: setattr(
            tv.ctx, "versions", versions.load(releases.publish_components(release_server, version, portable))
        )
        tv.release("1.0.0")
        tv.on = lambda name: _on(tv, name)
        tv.ran = lambda: _lines(root / "systemd/ran.log")
        tv.programs = lambda: sessions.processes(f"{tv.env['HOME']}/.local/share/")
        try:
            yield tv
        finally:
            tv.lines.clear()
            services.remove_all(tv.ctx)
            tv.session.logout()
            for pid in tv.programs():
                os.kill(pid, signal.SIGKILL)


def _place(tv) -> None:
    release, program = tv.ctx.paths.releases / "1.0.0", tv.ctx.paths.program
    release.mkdir(parents=True)
    tv.ctx.paths.current.symlink_to(release)
    program.write_text(
        f"#!{sys.executable}\nimport sys\nsys.path.insert(0, {str(ROOT / 'src')!r})\n"
        "from bigscreen_suite.cli import main\nsys.exit(main())\n"
    )
    program.chmod(0o755)
    tv.ctx.paths.bin.mkdir(parents=True, exist_ok=True)
    tv.ctx.paths.launcher.symlink_to(program)


def _lines(path: Path) -> list[str]:
    return path.read_text().splitlines() if path.exists() else []


def _on(tv, name: str) -> None:
    """Another service manager from now on, as a new command sees it."""
    facts = platforms.look("neon")["facts"]
    init = {**INIT[name], "service_dir": tv.env["STUB_RUNIT"] if name == "runit-user" else None}
    facts["init"] = {**facts["init"], **{key: probe.fact(value) for key, value in init.items()}}
    tv.has(facts)
    managers = str(releases.HERE / "managers")
    path = tv.env["PATH"].replace(f"{managers}{os.pathsep}", "")
    tv.env["PATH"] = f"{managers}{os.pathsep}{path}" if name in ("runit-user", "dinit-user") else path
    for environ in (tv.ctx.system.environ,):
        environ["PATH"] = tv.env["PATH"]
        environ["BIGSCREEN_PROBE_FACTS"] = str(tv.root / "facts.json")
        environ["WAYLAND_DISPLAY"] = tv.env["WAYLAND_DISPLAY"]
        environ["STUB_RUNIT"] = tv.env["STUB_RUNIT"]
    tv.env["BIGSCREEN_PROBE_FACTS"] = str(tv.root / "facts.json")
    fresh(tv)


def fresh(tv) -> None:
    """What the next command starts with."""
    tv.ctx._facts = tv.ctx._init = tv.ctx._services = None


def record(tv) -> dict:
    return state.read(tv.ctx.paths.state / "install.json")


def units(tv, repo: str) -> tuple[str, bool]:
    backend = tv.ctx.services
    return backend.unit(f"{repo}.service").active, backend.unit(f"{repo}-update.timer").enabled


def run(tv, *argv: str) -> int:
    fresh(tv)
    tv.lines.clear()
    return cli.run(argv, tv.ctx.system.environ, lambda environ: tv.ctx)


def ask_again(tv, *argv: str) -> int:
    """The same, told to go by what the system is now."""
    tv.ctx.system.environ[services.VARIABLE] = "auto"
    try:
        return run(tv, *argv)
    finally:
        del tv.ctx.system.environ[services.VARIABLE]


# A life on each.


@pytest.mark.parametrize("name", OTHERS)
def test_a_life_on_each_backend(tv, name):
    tv.on(name)
    assert run(tv, "install", "--only", "glance,remote") == 0
    assert tv.ctx.services.name == name
    assert record(tv)["service_backend"] == name
    assert tv.calls() == [], "no systemctl"
    assert [units(tv, repo) for repo in ("plasma-glance", "bigscreen-remote")] == [("active", True)] * 2
    assert "plasma-glance 1.0.0 serves on wayland-1" in tv.ran()
    before = tv.programs()
    assert run(tv, "install", "--only", "glance,remote") == 0
    assert set(before) <= set(tv.programs())

    tv.release("1.1.0")
    assert run(tv, "install", "--only", "glance,remote", "--no-auto-update") == 0
    assert units(tv, "plasma-glance") == ("active", False)
    assert "plasma-glance 1.1.0 serves on wayland-1" in tv.ran()

    assert run(tv, "update", "--only", "glance") == 0
    assert sessions.until(lambda: f"plasma-glance 1.1.0 updates for {name}" in tv.ran())

    # Logged out and in again.
    tv.session.logout()
    seen = len(tv.ran())
    tv.session.login()
    tv.ctx.system.environ["WAYLAND_DISPLAY"] = tv.env["WAYLAND_DISPLAY"]
    assert sessions.until(
        lambda: (
            {"plasma-glance 1.1.0 serves on wayland-2", "bigscreen-remote 1.1.0 serves on wayland-2"}
            <= set(tv.ran()[seen:])
        )
    )

    assert run(tv, "uninstall") == 0
    assert sessions.until(lambda: not tv.programs())
    assert not tv.ctx.paths.suite.exists()
    left = [p for p in tv.ctx.paths.config.rglob("*") if p.is_file() or p.is_symlink()]
    assert left == []
    assert list((tv.root / "service").iterdir()) == []


@pytest.mark.parametrize("name", ["systemd-user", *OTHERS])
@pytest.mark.parametrize("key", ["glance", "ambient"])
def test_updates_that_were_switched_off_stay_off(tv, name, key):
    tv.on(name)
    timer, suite = f"plasma-{key}-update.timer", "bigscreen-suite-update.timer"
    assert run(tv, "install", "--only", key) == 0
    assert run(tv, "service", "auto-update", timer, "off") == 0
    assert tv.ctx.services.disable(suite) == 0
    tv.release("1.1.0")
    assert run(tv, "install", "--only", f"{key},remote") == 0
    assert BY_KEY[key].installed(tv.ctx.paths) == "1.1.0"
    assert units(tv, f"plasma-{key}") == ("active", False)
    assert units(tv, "bigscreen-remote") == ("active", True), "a first install has them on"
    assert not tv.ctx.services.unit(suite).enabled
    # One that does not stay up and goes back changes nothing about it either.
    (tv.root / "systemd/broken").write_text(f"plasma-{key} 1.2.0\n")
    tv.release("1.2.0")
    run(tv, "install", "--only", key)
    assert not tv.ctx.services.unit(timer).enabled
    assert run(tv, "service", "auto-update", timer, "on") == 0
    tv.release("1.3.0")
    assert run(tv, "install", "--only", key) == 0
    assert tv.ctx.services.unit(timer).enabled


@pytest.mark.parametrize("name", ["systemd-user", *OTHERS])
def test_updates_that_ambient_recorded_as_switched_off_stay_off(tv, name):
    """Ambient's own installer, run where nothing ran its timer, notes --no-auto-update in its data
    folder. The timer that the suite then gives it starts switched off."""
    tv.on("none")
    assert run(tv, "install", "--only", "ambient") == 0
    declined = tv.ctx.paths.data / "plasma-ambient/no-auto-update"
    declined.write_text("")
    timer = "plasma-ambient-update.timer"
    tv.on(name)
    for version in ("1.0.0", "1.1.0"):
        tv.release(version)
        assert ask_again(tv, "install", "--only", "ambient") == 0
        assert not tv.ctx.services.unit(timer).enabled
        assert "switched off before: plasma-ambient" in tv.text
    # Switched on since, in whatever way: a note that is still there does not count any more.
    assert run(tv, "service", "auto-update", timer, "on") == 0
    tv.release("1.2.0")
    assert run(tv, "install", "--only", "ambient") == 0
    assert tv.ctx.services.unit(timer).enabled


@pytest.mark.parametrize("name", OTHERS)
def test_an_upgrade_that_does_not_stay_up_goes_back(tv, name):
    tv.on(name)
    assert run(tv, "install", "--only", "glance") == 0
    (tv.root / "systemd/broken").write_text("plasma-glance 1.1.0\n")
    tv.release("1.1.0")
    assert run(tv, "install", "--only", "glance") == 1
    assert "plasma-glance: its installer failed (exit status 6)" in tv.text
    assert BY_KEY["glance"].installed(tv.ctx.paths) == "1.0.0"
    assert sessions.until(lambda: units(tv, "plasma-glance") == ("active", True))


@pytest.mark.parametrize("name", OTHERS)
def test_a_first_install_that_does_not_stay_up_is_a_failure(tv, name):
    tv.on(name)
    (tv.root / "systemd/broken").write_text("plasma-glance 1.0.0\n")
    assert run(tv, "install", "--only", "glance") == 1
    assert "plasma-glance.service does not stay up; see: tail -n 50 " in tv.text
    log = tv.ctx.paths.state / "log/plasma-glance.log"
    assert log.exists()
    assert run(tv, "doctor") == 1
    assert "plasma-glance.service has failed; see tail -n 50" in tv.text
    assert "bigscreen-suite service restart plasma-glance.service" in tv.text


# From one to another.


@pytest.mark.parametrize("before", ["systemd-user", *OTHERS])
@pytest.mark.parametrize("after", ["systemd-user", *OTHERS])
def test_moving_from_one_backend_to_another(tv, before, after):
    if before == after:
        return
    config = tv.ctx.paths.home / ".config"
    kept = {
        config / "plasma-glance/config.json": b'{"tiles": [1, 2]}',
        config / "bigscreen-remote/paired.json": b"\x00keys\xff",
    }
    for path, data in kept.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    tv.on(before)
    assert run(tv, "install", "--only", "glance,remote") == 0
    assert run(tv, "service", "auto-update", "bigscreen-remote-update.timer", "off") == 0
    assert tv.ctx.services.disable("bigscreen-suite-update.timer") == 0
    old = tv.ctx.services

    tv.on(after)
    if before != "systemd-user":
        found = json.loads(_doctor(tv))["findings"]
        assert "service.backend-changed" in {f["code"] for f in found}
    # `--only` names one; the other one is here too, and moves with it.
    assert run(tv, "install", "--only", "glance") == 2, "not without being told to"
    assert ask_again(tv, "install", "--only", "glance") == 0
    assert f"The services move from {before} to {after}; settings stay as they are." in tv.lines
    assert record(tv)["service_backend"] == after
    now = tv.ctx.services
    assert now.auto_update_enabled(BY_KEY["glance"])
    assert not now.auto_update_enabled(BY_KEY["remote"])
    assert not now.unit("bigscreen-suite-update.timer").enabled
    assert [now.unit(f"{repo}.service").active for repo in ("plasma-glance", "bigscreen-remote")] == [
        "active"
    ] * 2
    assert not old.created()
    if before == "systemd-user":
        assert list(tv.ctx.paths.units.rglob("*.service")) == []
    if after == "systemd-user":
        assert not (tv.ctx.paths.suite / "services").exists()
    assert {path: path.read_bytes() for path in kept} == kept


def _doctor(tv) -> str:
    run(tv, "doctor", "--json")
    return tv.text


def test_a_move_is_judged_by_the_release_that_moves(tv):
    """Moving takes the services of the installed release over and installs no newer one."""
    tv.release("0.10.0")
    tv.on("xdg-supervisor")
    assert run(tv, "install", "--only", "assist") == 0
    tv.release("0.10.2")
    tv.on("runit-user")
    facts = json.loads((tv.root / "facts.json").read_text())["facts"]
    facts["python"]["typing"]["no_type_check_decorator"] = probe.fact(False)
    tv.has(facts)
    ask_again(tv, "install")
    assert BY_KEY["assist"].installed(tv.ctx.paths) == "0.10.0"
    assert "plasma-assist: it may not run here: its library dbus-next" in tv.text
    assert record(tv)["verdicts"]["plasma-assist"]["state"] == "blocked"


def test_moving_switches_on_what_could_not_be_before(tv):
    tv.on("systemd-user")
    tv.ctx.system.environ["STUB_SYSTEMCTL_FAIL"] = "enable"
    assert run(tv, "install", "--only", "remote") == 1
    del tv.ctx.system.environ["STUB_SYSTEMCTL_FAIL"]
    assert "bigscreen-suite" in record(tv)["auto_update_failed"]
    tv.on("xdg-supervisor")
    ask_again(tv, "install", "--only", "glance")
    assert tv.ctx.services.unit("bigscreen-suite-update.timer").enabled
    assert record(tv)["auto_update_failed"] == []


def test_moving_with_releases_that_know_systemd_only(tv):
    tv.release("1.0.0", portable=False)
    tv.on("systemd-user")
    assert run(tv, "install", "--only", "glance") == 0
    tv.on("xdg-supervisor")
    assert ask_again(tv, "install", "--only", "glance") == 0
    assert "plasma-glance: this release does not say how to run it without systemd" in tv.text
    assert manage.update(tv.ctx, "glance") == 1
    # An installed release newer than the tested one is not replaced by it: its installer is named.
    run(tv, "uninstall", "--only", "glance")
    tv.release("2.0.0", portable=False)
    tv.on("systemd-user")
    assert ask_again(tv, "install", "--only", "glance") == 0
    tv.release("1.0.0")
    tv.on("xdg-supervisor")
    assert ask_again(tv, "install", "--only", "glance") == 1
    assert "plasma-glance 2.0.0: its services have to be made again for xdg-supervisor" in tv.text


def test_a_record_without_a_backend_is_systemds(tv):
    """install.json as the release before this one wrote it (recorded in the golden files)."""
    tv.on("systemd-user")
    assert run(tv, "install", "--only", "glance") == 0
    golden = json.loads((releases.HERE / "golden/neon-default.json").read_text())[0]["files"]
    old = golden[".local/share/bigscreen-suite/state/install.json"][1]
    assert "service_backend" not in old
    (tv.ctx.paths.state / "install.json").write_text(old)
    assert run(tv, "status", "--json") == 0
    assert json.loads(tv.text)["suite"]["service_backend"] == "systemd-user"
    tv.on("dinit-user")
    fresh(tv)
    assert services.previous(tv.ctx).name == services.current(tv.ctx).name == "systemd-user"
    assert ask_again(tv, "install", "--only", "glance") == 0
    assert not services.BACKENDS["systemd-user"](tv.ctx).created()


# A shell that does not see what runs the services: a container that shares HOME, su, cron, ssh.


def everything(tv) -> dict:
    """Every file under HOME but what running services write."""
    home, found = tv.ctx.paths.home, {}
    for path in home.rglob("*"):
        if path.is_symlink():
            found[path] = path.readlink()
        elif path.is_file() and path.parent.name not in ("log", "download"):
            found[path] = path.read_bytes()
    return found


@pytest.mark.parametrize("recorded", [True, False])
@pytest.mark.parametrize("name", ["systemd-user", *OTHERS])
def test_a_shell_that_does_not_see_the_manager_changes_nothing(tv, capsys, name, recorded):
    if not recorded and name != "systemd-user":
        return
    tv.on(name)
    assert run(tv, "install", "--only", "glance") == 0
    if not recorded:  # as the release before this one left it
        record_ = {k: v for k, v in record(tv).items() if k != "service_backend"}
        (tv.ctx.paths.state / "install.json").write_text(json.dumps(record_))
    assert sessions.until(lambda: not list(tv.ctx.paths.state.glob("*.tmp")))
    before, calls = everything(tv), tv.calls()
    for seen in ("none", "xdg-supervisor", "runit-user"):
        if seen == name:
            continue
        tv.on(seen)
        for argv in (["install"], ["install", "--only", "glance"], ["install", "--no-auto-update"]):
            assert run(tv, *argv) == 2
            said = capsys.readouterr().err
            assert f"are run by {name}, but from here {seen} would run them" in said
            assert "Nothing was changed" in said and said.endswith(
                f"{services.VARIABLE}={'none' if seen == 'none' else 'auto'} bigscreen-suite install\n"
            )
        assert (everything(tv), tv.calls()) == (before, calls)
        assert tv.ctx.services.name == name, "every other command goes on with it"
    # `auto` does not mean nothing at all: that has to be named.
    tv.on("none")
    assert ask_again(tv, "install") == 2
    assert f"{services.VARIABLE}=none" in capsys.readouterr().err
    assert (everything(tv), tv.calls()) == (before, calls)
    tv.ctx.system.environ[services.VARIABLE] = "none"
    assert run(tv, "install", "--only", "glance") in (0, 1)
    assert record(tv)["service_backend"] == "none"


DAMAGED = {
    "missing": None,
    "garbage": b"\x00\xffnot json{",
    "empty": b"",
    "truncated": b'{"service_backend": "systemd-us',
    "array": b"[1, 2]",
    "null": b'{"service_backend": null, "verdicts": null, "programs": null, "results": null, "apps": null}',
    "lists": b'{"service_backend": ["x"], "service_backend_asked": ["none"], "verdicts": [1], "apps": {}}',
    "objects": b'{"service_backend": {}, "service_backend_asked": {}, "verdicts": {"plasma-glance": 1}}',
    "numbers": b'{"service_backend": 5, "service_backend_asked": 5, "verdicts": 5, "results": 5, "apps": 5}',
    "unknown": b'{"service_backend": "upstart", "service_backend_asked": "upstart"}',
}


def _units(tv) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in tv.ctx.paths.units.iterdir() if path.is_file()}


@pytest.mark.parametrize("seen", ["none", "xdg-supervisor"])
@pytest.mark.parametrize("kind", DAMAGED)
def test_a_damaged_record_ends_no_command_and_moves_nothing(tv, kind, seen):
    tv.on("systemd-user")
    assert run(tv, "install", "--only", "glance") == 0
    path, damaged = tv.ctx.paths.state / "install.json", DAMAGED[kind]
    path.unlink() if damaged is None else path.write_bytes(damaged)
    before = _units(tv)
    tv.on(seen)
    for argv, codes in (
        (["install"], {2}),
        (["install", "--only", "glance"], {2}),
        (["status"], {0}),
        (["status", "--json"], {0}),
        (["doctor"], {0, 1}),
        (["maintain"], {0, 1}),
        (["update", "--only", "glance"], {0}),
        (["service", "status", "plasma-glance.service"], {0}),
    ):
        assert run(tv, *argv) in codes, argv
        assert tv.ctx.services.name == "systemd-user"
        assert _units(tv) == before
    # Where the manager is seen, an install puts the record right.
    tv.on("systemd-user")
    assert run(tv, "install", "--only", "glance") == 0
    assert record(tv)["service_backend"] == "systemd-user"
    assert isinstance(record(tv)["verdicts"], dict) and _units(tv) == before


@pytest.mark.parametrize("recorded", [True, False])
@pytest.mark.parametrize("value", ["none", "xdg-supervisor", "auto", ""])
def test_the_variable_moves_nothing_but_an_install(tv, value, recorded):
    tv.on("systemd-user")
    assert run(tv, "install", "--only", "glance") == 0
    if not recorded:
        kept = {k: v for k, v in record(tv).items() if k != "service_backend"}
        (tv.ctx.paths.state / "install.json").write_text(json.dumps(kept))
    before = _units(tv)
    for seen in ("none", "xdg-supervisor"):
        tv.on(seen)
        tv.ctx.system.environ[services.VARIABLE] = value
        for argv in (
            ["status"],
            ["maintain"],
            ["update"],
            ["service", "restart", "plasma-glance.service"],
            ["service", "auto-update", "plasma-glance-update.timer", "off"],
        ):
            run(tv, *argv)
            assert tv.ctx.services.name == "systemd-user", argv
            assert _units(tv) == before, argv
            assert record(tv).get("service_backend", "systemd-user") == "systemd-user"
    calls = len(tv.calls())
    assert run(tv, "uninstall") == 0
    assert any("disable --now bigscreen-suite-update.timer" in call for call in tv.calls()[calls:])
    assert not tv.ctx.paths.units.exists() or _units(tv) == {}


# A shell without XDG_RUNTIME_DIR, such as one over ssh.


def _supervisor(tv) -> int:
    return state.read(tv.ctx.paths.state / "running.json").get("supervisor", {}).get("pid", 0)


def test_a_shell_without_the_runtime_folder_reaches_the_supervisor(tv):
    tv.on("xdg-supervisor")
    assert run(tv, "install", "--only", "glance") == 0
    first, seen = _supervisor(tv), len(tv.ran())
    for name in ("XDG_RUNTIME_DIR", "WAYLAND_DISPLAY"):
        del tv.ctx.system.environ[name]
    assert run(tv, "service", "status", "plasma-glance.service") == 0
    assert tv.lines == ["plasma-glance.service: active, enabled (xdg-supervisor)"]
    assert run(tv, "service", "restart", "plasma-glance.service") == 0
    assert sessions.until(lambda: len(tv.ran()) == seen + 1), "really restarted"
    assert run(tv, "service", "stop", "plasma-glance.service") == 0
    assert run(tv, "service", "status", "plasma-glance.service") == 3
    assert run(tv, "service", "start", "plasma-glance.service") == 0
    assert run(tv, "install", "--only", "glance") == 0
    assert _supervisor(tv) == first, "and it is still the one"
    assert run(tv, "uninstall") == 0
    assert sessions.until(lambda: not tv.programs())
    assert not (Path(tv.env["XDG_RUNTIME_DIR"]) / "bigscreen-suite").exists()


def test_nothing_is_called_done_that_nobody_answered(tv):
    tv.on("xdg-supervisor")
    assert run(tv, "install", "--only", "glance") == 0
    path = tv.ctx.paths.state / "running.json"
    noted = state.read(path)
    # Seen from a container: the supervisor of this boot has a number that means nothing here.
    away = {**noted["supervisor"], "id": "elsewhere", "space": noted["supervisor"]["space"] + " away"}
    for name in ("XDG_RUNTIME_DIR", "WAYLAND_DISPLAY"):
        del tv.ctx.system.environ[name]
    state.write(path, {**noted, "supervisor": away})
    for verb in ("restart", "stop"):
        assert run(tv, "service", verb, "plasma-glance.service") == 1
        assert "cannot be reached from here" in tv.text
    assert run(tv, "service", "status", "plasma-glance.service") == 3
    assert tv.lines == ["plasma-glance.service: unknown, enabled (xdg-supervisor)"]
    state.write(path, noted)
    # It lives and does not answer: no second one is started beside it.
    tv.ctx.services.ask = lambda do, name="": None
    tv.ctx.system.environ["XDG_RUNTIME_DIR"] = tv.env["XDG_RUNTIME_DIR"]
    tv.ctx.system.environ["WAYLAND_DISPLAY"] = tv.env["WAYLAND_DISPLAY"]
    assert tv.ctx.services._begin() == 1
    assert tv.ctx.services.restart("plasma-glance.service") == 1
    fresh(tv)
    assert tv.ctx.services.ask("status") is not None


def test_a_restart_brings_a_killed_supervisor_back(tv):
    tv.on("xdg-supervisor")
    assert run(tv, "install", "--only", "glance") == 0
    _kill_the_supervisor(tv)
    assert run(tv, "service", "restart", "plasma-glance.service") == 0
    assert sessions.until(lambda: units(tv, "plasma-glance")[0] == "active")
    assert run(tv, "service", "disable", "plasma-glance.service") == 0
    _kill_the_supervisor(tv)
    assert run(tv, "service", "restart", "plasma-glance.service") == 0, "also one that is not enabled"
    assert sessions.until(lambda: units(tv, "plasma-glance")[0] == "active")
    # With nobody logged in: what is enabled waits, and nothing else can be said to be done.
    _kill_the_supervisor(tv)
    tv.session.logout()
    assert run(tv, "service", "stop", "plasma-glance.service") == 0
    assert sessions.until(lambda: not tv.programs()), "what it left has ended too"
    assert run(tv, "service", "restart", "plasma-glance.service") == 1
    assert run(tv, "service", "enable", "plasma-glance.service") == 0
    assert run(tv, "service", "restart", "plasma-glance.service") == 0
    assert run(tv, "service", "status", "plasma-glance.service") == 0
    assert tv.lines == ["plasma-glance.service: waiting, enabled (xdg-supervisor)"]


# Folders that cannot be written.


@pytest.mark.parametrize("name", ["runit-user", "dinit-user"])
def test_a_folder_that_cannot_be_written_is_said(tv, name):
    tv.on(name)
    folder = tv.root / "service" if name == "runit-user" else tv.ctx.paths.config / "dinit.d"
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o500)
    try:
        assert run(tv, "install", "--only", "glance", "--no-auto-update") == 1
        assert f"plasma-glance: {folder}" in tv.text and "Permission denied" in tv.text
        assert f"chown {os.getuid()}:{os.getgid()} {folder}" in tv.text
        assert "then run the same bigscreen-suite install again" in tv.text
        assert "plasma-glance: failed" in tv.lines
    finally:
        folder.chmod(0o700)
    # The same command again does what it says, and leaves the setting alone.
    assert run(tv, "install", "--only", "glance") == 0
    assert "plasma-glance: kept" in tv.lines
    assert sessions.until(lambda: units(tv, "plasma-glance")[0] == "active")
    assert not tv.ctx.services.auto_update_enabled(BY_KEY["glance"])
    folder.chmod(0o500)
    try:
        assert run(tv, "uninstall") == 0
        assert "Permission denied" in tv.text
    finally:
        folder.chmod(0o700)


def test_components_that_were_there_before_the_suite_say_systemd(tv, capsys):
    tv.ctx.paths.units.mkdir(parents=True)
    (tv.ctx.paths.units / "plasma-glance.service").write_text("[Unit]\n")
    tv.on("none")
    before = everything(tv)
    assert run(tv, "install", "--only", "glance") == 2
    assert "are run by systemd-user" in capsys.readouterr().err
    assert everything(tv) == before


def test_the_first_install_where_systemd_does_not_answer(tv):
    """The system is systemd's, so nothing else is chosen: its commands fail and say so."""
    tv.on("none")
    facts = json.loads((tv.root / "facts.json").read_text())["facts"]
    facts["init"]["system"] = probe.fact("systemd")
    tv.has(facts)
    assert run(tv, "install", "--only", "glance") == 0
    assert record(tv)["service_backend"] == "systemd-user"
    assert tv.calls() != []


# Nobody is logged in.


@pytest.mark.parametrize("name", OTHERS)
def test_an_update_while_nobody_is_logged_in_is_kept(tv, name):
    tv.on(name)
    assert run(tv, "install", "--only", "glance") == 0
    tv.session.logout()
    if name != "xdg-supervisor":
        assert run(tv, "service", "restart", "plasma-glance.service") == 0
    assert sessions.until(lambda: run(tv, "service", "status", "plasma-glance.service") == 0)
    assert tv.lines == [f"plasma-glance.service: waiting, enabled ({name})"]
    assert run(tv, "service", "status", "plasma-glance.service", "--json") == 0
    assert json.loads(tv.text)["active"] == "waiting"
    assert "service.not-running" not in _doctor(tv)
    tv.release("1.1.0")
    assert run(tv, "install", "--only", "glance") == 0
    assert BY_KEY["glance"].installed(tv.ctx.paths) == "1.1.0"
    assert run(tv, "service", "disable", "plasma-glance.service") == 0
    assert run(tv, "service", "status", "plasma-glance.service") == 3, "that one is only off"
    assert run(tv, "service", "enable", "plasma-glance.service") == 0
    tv.session.login()
    assert sessions.until(lambda: "plasma-glance 1.1.0 serves on wayland-2" in tv.ran())
    assert sessions.until(lambda: units(tv, "plasma-glance")[0] == "active")


# A supervisor that was killed.


def _kill_the_supervisor(tv) -> None:
    pid = state.read(tv.ctx.paths.state / "running.json")["supervisor"]["pid"]
    os.kill(pid, signal.SIGKILL)
    assert sessions.until(lambda: tv.ctx.services.ask("status") is None)


def _served(tv) -> list[int]:
    return sessions.processes(f"{BY_KEY['glance'].data(tv.ctx.paths)}/bin/serve")


def test_what_a_killed_supervisor_left_is_ended_first(tv):
    tv.on("xdg-supervisor")
    program = BY_KEY["glance"].data(tv.ctx.paths) / "bin/serve"
    assert run(tv, "install", "--only", "glance") == 0
    # A program that keeps its own name, to be found by it.
    program.write_text("#!/bin/sh\nwhile :; do sleep 1; done\n")
    assert run(tv, "service", "restart", "plasma-glance.service") == 0
    assert sessions.until(lambda: len(_served(tv)) == 1)
    (first,) = _served(tv)
    _kill_the_supervisor(tv)
    assert _served(tv) == [first]
    assert tv.ctx.services._begin() == 0
    assert sessions.until(lambda: len(_served(tv)) == 1 and _served(tv) != [first])
    # One that holds the lock and does not answer is left to end them itself.
    backend = tv.ctx.services
    _kill_the_supervisor(tv)
    with supervisor.alone(backend.runtime):
        backend._finish()
        assert len(_served(tv)) == 1
    assert backend._begin() == 0
    assert sessions.until(lambda: tv.ctx.services.ask("status") is not None and len(_served(tv)) == 1)
    # And when nobody starts another one, uninstall ends them.
    _kill_the_supervisor(tv)
    assert len(_served(tv)) == 1
    assert run(tv, "uninstall") == 0
    assert sessions.until(lambda: not _served(tv))


# Choosing.


def test_the_owner_may_name_the_backend(tv, capsys):
    tv.on("systemd-user")
    tv.ctx.system.environ[services.VARIABLE] = "xdg-supervisor"
    assert run(tv, "install", "--only", "glance") == 0
    assert record(tv)["service_backend_asked"] == "xdg-supervisor"
    del tv.ctx.system.environ[services.VARIABLE]
    assert run(tv, "install", "--only", "glance") == 0, "it is remembered"
    assert record(tv)["service_backend"] == "xdg-supervisor"
    tv.ctx.system.environ[services.VARIABLE] = "auto"
    assert run(tv, "install", "--only", "glance") == 0
    assert (record(tv)["service_backend"], record(tv)["service_backend_asked"]) == ("systemd-user", "")
    tv.ctx.system.environ[services.VARIABLE] = "upstart"
    assert run(tv, "install", "--only", "glance") == 2
    assert "must be auto or one of systemd-user, dinit-user" in capsys.readouterr().err


def test_where_nothing_starts_services(tv):
    tv.on("none")
    assert run(tv, "install", "--only", "glance") == 0
    assert "plasma-glance: nothing here starts services, so start its program yourself." in tv.text
    assert "Nothing here starts services or nightly updates" in tv.text
    assert "service.no-backend" in _doctor(tv)
    assert run(tv, "update", "--only", "glance") == 0
    assert "plasma-glance 1.0.0 updates for none" in tv.ran()
    backend = tv.ctx.services
    assert backend.start("plasma-glance.service") == 1
    assert backend.enable("plasma-glance.service") == 1
    assert backend.logs("x") == "its own output"
    (BY_KEY["glance"].data(tv.ctx.paths) / "bin/update").unlink()
    assert run(tv, "update", "--only", "glance") == 1
    assert "cannot start " in tv.text
    assert run(tv, "uninstall") == 0
    # And from there to a system that has something.
    _place(tv)
    tv.on("none")
    assert run(tv, "install", "--only", "glance") == 0
    tv.on("xdg-supervisor")
    assert run(tv, "install", "--only", "glance") == 0


# What goes wrong.


@pytest.mark.parametrize("name", OTHERS)
def test_installed_without_a_session(tv, name):
    """Over ssh, nobody logged in: it all starts at the next login."""
    tv.session.logout()
    tv.on(name)
    assert run(tv, "install", "--only", "glance") == 0
    assert "No Plasma session is running: the services start when you next log in." in tv.lines
    assert tv.ctx.services.unit("plasma-glance.service").active == "waiting"
    assert tv.ran() == []
    tv.session.login()
    assert sessions.until(lambda: "plasma-glance 1.0.0 serves on wayland-2" in tv.ran())


@pytest.mark.parametrize("name", OTHERS)
def test_services_that_cannot_be_read(tv, name):
    tv.on(name)
    assert run(tv, "install", "--only", "glance") == 0
    path = BY_KEY["glance"].data(tv.ctx.paths) / "services.json"
    path.write_text("{")
    assert tv.ctx.services.adopt(BY_KEY["glance"], True) is False
    assert "plasma-glance: its services cannot be used: " in tv.text
    # What was known of it goes on.
    assert run(tv, "service", "restart", "plasma-glance.service") == 0


@pytest.mark.parametrize("name", OTHERS)
def test_a_release_with_other_services(tv, name):
    tv.on(name)
    assert run(tv, "install", "--only", "glance") == 0
    path = BY_KEY["glance"].data(tv.ctx.paths) / "services.json"
    raw = json.loads(path.read_text())
    helper = {**raw["services"][0], "name": "plasma-glance-helper"}
    raw["services"].append(helper)
    path.write_text(json.dumps(raw))
    assert tv.ctx.services.adopt(BY_KEY["glance"], True)
    assert tv.ctx.services.unit("plasma-glance-helper.service").active == "active"
    raw["services"].pop()
    raw["services"][0]["restart"]["limit"] = 2
    path.write_text(json.dumps(raw))
    assert run(tv, "service", "restart", "plasma-glance.service") == 0
    assert tv.ctx.services.unit("plasma-glance-helper.service").missing
    assert sessions.until(lambda: units(tv, "plasma-glance") == ("active", True))


def test_a_service_is_watched_until_it_stays_the_same(tv, monkeypatch):
    tv.on("xdg-supervisor")
    backend, spec = tv.ctx.services, specs.suite(tv.ctx.paths.program)
    monkeypatch.setattr(stored, "STARTING", 0.6)

    def watched(*states: str) -> list[str]:
        """`states` one after the other, the last two for ever."""
        left = list(states)
        monkeypatch.setattr(backend, "_state", lambda _: (left.append(left[-2]), left.pop(0))[1])
        return backend._settled([spec])

    assert watched("active", "active") == []
    assert watched("inactive", "inactive") == [], "no session yet"
    assert watched("activating", "active", "activating", "failed", "failed") == [spec.service]
    assert watched("activating", "activating") == [], "slow, but it never ended"
    assert watched("active", "activating") == [spec.service], "up whenever one looks, never for long"


def test_a_release_with_a_job_and_no_service(tv):
    tv.on("xdg-supervisor")
    assert run(tv, "install", "--only", "glance") == 0
    path = BY_KEY["glance"].data(tv.ctx.paths) / "services.json"
    said = json.loads(path.read_text())
    said["services"] = [service for service in said["services"] if "schedule" in service]
    path.write_text(json.dumps(said))
    assert tv.ctx.services.adopt(BY_KEY["glance"], True)
    assert units(tv, "plasma-glance") == ("inactive", True)


@pytest.mark.parametrize("name", OTHERS)
def test_an_uninstaller_that_fails_leaves_the_service(tv, name):
    tv.on(name)
    assert run(tv, "install", "--only", "glance") == 0
    tv.ctx.system.environ["FAKE_KEEP"] = "plasma-glance"
    assert run(tv, "uninstall") == 1
    assert "plasma-glance: its uninstaller failed (exit status 5)" in tv.lines
    assert units(tv, "plasma-glance") == ("active", True)
    del tv.ctx.system.environ["FAKE_KEEP"]


def test_a_file_of_the_owners_is_left_alone(tv):
    tv.on("dinit-user")
    mine = tv.ctx.paths.config / "dinit.d/plasma-glance"
    mine.parent.mkdir(parents=True)
    mine.write_text("type = internal\n")
    assert run(tv, "install", "--only", "glance") == 1
    assert "exists and is not the suite's; left as it is, so it is not started" in tv.text
    assert run(tv, "uninstall") == 0
    assert mine.read_text() == "type = internal\n"
    mine.unlink()


def test_a_link_of_the_owners_is_left_alone(tv):
    tv.on("runit-user")
    mine = tv.root / "service/plasma-glance"
    mine.mkdir()
    assert run(tv, "install", "--only", "glance") == 1
    assert "exists and is not the suite's; left as it is, so it is not started" in tv.text
    assert run(tv, "uninstall") == 0
    assert mine.is_dir()
    mine.rmdir()


@pytest.mark.parametrize(("name", "tool"), [("runit-user", "sv"), ("dinit-user", "dinitctl")])
def test_a_manager_that_does_not_do_it(tv, monkeypatch, name, tool):
    from bigscreen_suite.services.native import Native

    monkeypatch.setattr(Native, "patience", 0.3)
    tv.on(name)
    (tv.root / f"systemd/{tool}.fail").write_text("enable status start restart")
    assert run(tv, "install", "--only", "glance") == 1
    assert f"The suite's services could not be started ({name})." in tv.lines
    assert f"plasma-glance: its services could not be started ({name})" in tv.lines


def test_the_supervisor_does_not_come_up(tv, monkeypatch):
    from bigscreen_suite.services.native import Native
    from bigscreen_suite.services.xdg import Xdg

    for backend in (Native, Xdg):
        monkeypatch.setattr(backend, "patience", 0.3)
    tv.on("xdg-supervisor")
    program = tv.ctx.paths.program
    good = program.read_text()
    program.write_text("raise SystemExit(1)\n")
    assert tv.ctx.services._begin() == 1
    tv.on("dinit-user")
    assert tv.ctx.services._begin() == 1
    tv.on("xdg-supervisor")
    program.unlink()
    assert tv.ctx.services._begin() == 1
    tv.on("runit-user")
    assert tv.ctx.services._begin() == 1
    program.write_text(good)
    program.chmod(0o755)


# `service`.


def test_the_service_command(tv):
    tv.on("xdg-supervisor")
    assert run(tv, "install", "--only", "glance") == 0
    assert run(tv, "service", "status", "plasma-glance.service") == 0
    assert tv.lines == ["plasma-glance.service: active, enabled (xdg-supervisor)"]
    assert run(tv, "service", "status", "plasma-glance-update.service") == 3
    assert tv.lines == ["plasma-glance-update.service: inactive, static (xdg-supervisor)"]
    assert run(tv, "service", "status", "plasma-glance-update.timer", "--json") == 0
    assert json.loads(tv.text) == {
        "name": "plasma-glance-update.timer",
        "load": "loaded",
        "active": "active",
        "enabled": True,
        "backend": "xdg-supervisor",
    }
    assert run(tv, "service", "status", "nobody.service") == 4
    assert run(tv, "service", "auto-update", "nobody-update.timer") == 4
    assert run(tv, "service", "auto-update", "plasma-glance-update.timer") == 0
    assert tv.lines == ["on"]
    assert run(tv, "service", "disable", "plasma-glance-update.timer") == 0
    assert run(tv, "service", "auto-update", "plasma-glance-update.timer") == 0
    assert tv.lines == ["off"]
    assert run(tv, "service", "start", "plasma-glance-update.timer") == 0
    assert run(tv, "service", "enable", "plasma-glance-update.service") == 1
    assert "plasma-glance-update.service: could not enable it (xdg-supervisor)" in tv.lines
    for verb in ("start", "stop", "restart"):
        assert run(tv, "service", verb, "nobody.service") == 1
    assert run(tv, "service", "disable", "plasma-glance.service") == 0
    assert run(tv, "service", "status", "plasma-glance.service") == 3
    assert run(tv, "service", "auto-update", "plasma-glance.service") == 2
    assert run(tv, "service", "start", "plasma-glance.service", "on") == 2
    assert run(tv, "session") == 0, "nothing to hand over here"


@pytest.mark.parametrize("name", OTHERS)
def test_started_once_is_not_enabled(tv, name):
    tv.on(name)
    assert run(tv, "install", "--only", "glance") == 0
    assert run(tv, "service", "disable", "plasma-glance.service") == 0
    for verb in ("start", "restart"):
        assert run(tv, "service", verb, "plasma-glance.service") == 0
        assert sessions.until(lambda: units(tv, "plasma-glance")[0] == "active")
        assert not tv.ctx.services.unit("plasma-glance.service").enabled
    if name == "runit-user":
        assert (tv.ctx.paths.suite / "services/runit/plasma-glance/down").exists()
    if name == "dinit-user":
        assert not (tv.ctx.paths.config / "dinit.d/boot.d/plasma-glance").is_symlink()
    assert run(tv, "service", "enable", "plasma-glance.service") == 0
    assert tv.ctx.services.unit("plasma-glance.service").enabled


@pytest.mark.parametrize("name", OTHERS)
def test_stopped_stays_stopped(tv, name):
    tv.on(name)
    assert run(tv, "install", "--only", "glance") == 0
    assert run(tv, "service", "stop", "plasma-glance.service") == 0
    assert run(tv, "service", "status", "plasma-glance.service") == 3
    assert run(tv, "service", "start", "plasma-glance.service") == 0
    assert run(tv, "service", "disable", "plasma-glance.service") == 0
    seen = len(tv.ran())
    tv.session.logout()
    tv.session.login()
    tv.ctx.system.environ["WAYLAND_DISPLAY"] = tv.env["WAYLAND_DISPLAY"]
    assert sessions.until(lambda: tv.ctx.services.unit("bigscreen-suite-update.timer").active == "active")
    assert run(tv, "service", "status", "plasma-glance.service") == 3
    assert tv.ran()[seen:] == []


def test_systemd_through_the_same_command(tv):
    tv.on("systemd-user")
    assert run(tv, "install", "--only", "glance") == 0
    assert run(tv, "service", "restart", "plasma-glance.service") == 0
    assert run(tv, "service", "status", "plasma-glance.service") == 0
    assert run(tv, "service", "stop", "plasma-glance.service") == 0
    assert run(tv, "service", "start", "plasma-glance-update.timer") == 0
    assert tv.calls()[-1].endswith("start plasma-glance-update.timer")
    assert run(tv, "service", "auto-update", "plasma-glance-update.timer", "off") == 0
    assert units(tv, "plasma-glance") == ("inactive", False)
    backend = tv.ctx.services
    assert backend.set_auto_update(BY_KEY["glance"], True) == 0
    assert backend.auto_update_enabled(BY_KEY["glance"])


def test_a_job_without_a_supervisor_to_run_it(tv):
    tv.on("xdg-supervisor")
    tv.session.logout()
    assert run(tv, "install", "--only", "glance") == 0
    assert run(tv, "service", "start", "plasma-glance-update.service") == 1
    assert run(tv, "service", "start", "plasma-glance.service") == 1
    assert run(tv, "service", "start", "plasma-glance-update.timer") == 1
    tv.session.login()


def test_the_session_is_found_from_a_login_over_ssh(tv, monkeypatch):
    """Without a display of its own, the variables come from the shell that runs."""
    tv.on("xdg-supervisor")
    shell = dict(tv.ctx.system.environ)
    del tv.ctx.system.environ["WAYLAND_DISPLAY"]
    monkeypatch.setattr(
        Context,
        "host",
        lambda self: type("Shells", (), {"shell_environments": lambda s: [({}, ""), (shell, "")]})(),
    )
    assert sessions_module.of_desktop(tv.ctx)["WAYLAND_DISPLAY"] == "wayland-1"


def test_the_suites_own_job_is_what_the_unit_files_say(tv):
    """One schedule and one rule, told twice: data/*.timer and *.service.in, and spec.suite."""
    data = ROOT / "src/bigscreen_suite/data"
    timer = (data / "bigscreen-suite-update.timer").read_text()
    service = (data / "bigscreen-suite-update.service.in").read_text()
    job = specs.suite(Path("/p"))
    assert f"OnCalendar=*-*-* {job.schedule.at}:00" in timer
    assert f"RandomizedDelaySec={job.schedule.spread // 60}min" in timer
    assert f"OnStartupSec={job.schedule.after_session // 60}min" in timer
    assert f"Description={job.description}\n" in timer
    assert f"ExecStart={' '.join(job.program)}\n" == next(
        line + "\n" for line in service.replace("@PROGRAM@", "/p").splitlines() if "ExecStart" in line
    )
    assert f"RestartSec={job.restart.delay // 60}min" in service
    assert f"StartLimitBurst={job.restart.limit}\n" in service
    assert f"StartLimitIntervalSec={job.restart.within // 3600}h" in service


def test_an_install_that_was_cut_off_is_known(tv, monkeypatch):
    tv.on("xdg-supervisor")
    monkeypatch.setattr(install, "install_component", lambda *a, **k: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        run(tv, "install", "--only", "glance")
    assert record(tv)["service_backend"] == "xdg-supervisor"
    assert shutil.which("sh")


@pytest.mark.parametrize("name", OTHERS)
def test_an_install_that_was_killed_before_its_services_were_taken_over(tv, monkeypatch, name):
    tv.on(name)
    with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
        patch.setattr(Stored, "adopt", lambda *args: (_ for _ in ()).throw(KeyboardInterrupt))
        run(tv, "install", "--only", "glance")
    assert run(tv, "install", "--only", "glance") == 0, tv.text
    assert "plasma-glance: kept" in tv.lines
    assert units(tv, "plasma-glance") == ("active", True)
    assert record(tv)["unfinished"] == []


def test_an_install_that_was_killed_before_it_described_its_services(tv, monkeypatch):
    tv.on("xdg-supervisor")
    with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
        patch.setattr(Stored, "adopt", lambda *args: (_ for _ in ()).throw(KeyboardInterrupt))
        run(tv, "install", "--only", "glance")
    (BY_KEY["glance"].data(tv.ctx.paths) / "services.json").unlink()
    assert run(tv, "install", "--only", "glance") == 0, tv.text
    assert "plasma-glance: installed" in tv.lines
    assert units(tv, "plasma-glance") == ("active", True)


@pytest.mark.parametrize("name", ["runit-user", "dinit-user"])
def test_a_new_session_restarts_what_belongs_to_one(tv, name):
    tv.on(name)
    assert run(tv, "install", "--only", "glance") == 0
    before = len(tv.ran())
    assert run(tv, "session") == 0
    assert sessions.until(lambda: len(tv.ran()) > before)


def test_runit_follows_the_rule_for_starting_again(tv):
    """runit itself would start it for ever, and also after a good end."""
    tv.on("runit-user")
    assert run(tv, "install", "--only", "glance") == 0
    backend, store = tv.ctx.services, tv.ctx.services.store
    spec = store.specs()["plasma-glance"]  # on-failure, 3 within 30 s
    downs = lambda: [c for c in _lines(tv.root / "systemd/sv.log") if c.startswith("down ")]  # noqa: E731
    before = len(downs())
    for code, down in (("1", 0), ("-1", 0), ("3", 1), ("0", 2)):
        assert run(tv, "ended", "plasma-glance", code) == 0
        assert len(downs()) - before == down
    assert run(tv, "service", "restart", "plasma-glance.service") == 0, "with a clean record"
    assert sessions.until(lambda: units(tv, "plasma-glance")[0] == "active")
    before = len(downs())
    store.put(dataclasses.replace(spec, restart=specs.Restart("always", 1, 9, 30)))
    assert run(tv, "ended", "plasma-glance", "0") == 0
    store.put(dataclasses.replace(spec, restart=specs.Restart("no")))
    assert len(downs()) == before
    assert run(tv, "ended", "plasma-glance", "1") == 0
    assert len(downs()) == before + 1
    assert run(tv, "ended", "nobody", "1") == 1
    store.put(spec)
    assert backend.restart("plasma-glance.service") == 0


def test_the_bridge_without_an_uninstaller(tv):
    """Its services go; its files are the owner's to delete, as on systemd."""
    tv.on("xdg-supervisor")
    assert run(tv, "install", "--only", "bridge") == 0
    assert run(tv, "uninstall", "--only", "bridge") == 0
    said = next(line for line in tv.lines if "has no uninstaller" in line)
    assert "its services are gone already, then delete " in said and "systemd" not in said
    assert tv.ctx.services.unit("bigscreen-bridge.service").missing


def test_leftovers_of_another_backend_go_too(tv):
    tv.on("systemd-user")
    assert run(tv, "install", "--only", "glance") == 0
    left = services.BACKENDS["xdg-supervisor"](tv.ctx)
    left.install_suite(True)
    assert left.created()
    assert run(tv, "uninstall") == 0
    assert not left.created() and not left.entry.exists()


def test_systemd_that_is_gone_is_read_from_its_links(tv):
    """After systemd was replaced nothing answers; what was enabled is a link."""
    tv.on("systemd-user")
    assert run(tv, "install", "--only", "glance,remote") == 0
    units_folder = tv.ctx.paths.units
    wants = units_folder / "timers.target.wants"
    wants.mkdir()
    (wants / "plasma-glance-update.timer").symlink_to(units_folder / "plasma-glance-update.timer")
    (wants / "mine.timer").symlink_to(units_folder / "gone")
    (tv.root / "systemd/state.json").unlink()
    tv.ctx.system.environ["STUB_SYSTEMCTL_FAIL"] = "show enable disable daemon-reload"
    on = tv.ctx.services.leave()
    del tv.ctx.system.environ["STUB_SYSTEMCTL_FAIL"]
    assert on == {
        "plasma-glance-update.timer": True,
        "bigscreen-remote-update.timer": False,
        "bigscreen-suite-update.timer": False,
    }
    assert [path.name for path in wants.iterdir()] == ["mine.timer"], "the owner's own"


def test_the_commands_a_service_manager_runs(tv, monkeypatch):
    tv.on("xdg-supervisor")
    told = []
    monkeypatch.setattr(cli, "supervise", lambda ctx, timers: told.append(timers) or 0)
    assert run(tv, "supervise") == run(tv, "supervise", "--timers") == 0
    assert told == [False, True]
    assert run(tv, "run", "nobody") == 1
    assert "nobody is not a service of this installation" in tv.lines


def test_enforced_a_component_nobody_can_build_is_left_out(tv, release_server):
    """Not usable: left out of the default set, and a failure by name."""
    from tests.fixtures import programs as made

    made.publish(release_server, data=made.program(machine=platforms.ARM), repos=["plasma-glance"])
    facts = platforms.look("neon")["facts"]
    facts["build"]["cxx"] = probe.fact(False)
    tv.has(facts)
    fresh(tv)
    root = tv.root / "neon"
    root.mkdir()
    platforms.neon(root)
    tv.ctx.system.environ.update(BIGSCREEN_PROBE_ROOT=str(root), BIGSCREEN_SUITE_ENFORCE="1")
    assert run(tv, "install") == 0
    assert "plasma-glance: not supported here" in tv.lines
    assert run(tv, "install", "--only", "glance") == 1
    tv.ctx.system.environ["BIGSCREEN_SUITE_ENFORCE"] = "0"
    assert run(tv, "install") == 1
    assert "plasma-glance: failed" in tv.lines
