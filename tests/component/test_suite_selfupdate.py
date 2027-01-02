"""The suite updating itself (staged, checked, switched back) and its look at the update timers."""

import json
import zipfile
from pathlib import Path

from bigscreen_suite import install, selfupdate, state
from bigscreen_suite.components import BY_KEY
from bigscreen_suite.system import System
from tests.component.suite_support import television

SUITE = "plasma-bigscreen-suite"


def program(version: str, healthy: bool = True) -> bytes:
    """A stand-in for bigscreen-suite-<version>.pyz: a zip whose `health` prints its version."""
    path = Path(__file__).parent / f".program-{version}.zip"
    with zipfile.ZipFile(path, "w") as archive:
        body = f"print({version!r})" if healthy else "raise SystemExit('broken')"
        archive.writestr("__main__.py", f"import sys\nif sys.argv[1:] == ['health']:\n    {body}\n")
    data = path.read_bytes()
    path.unlink()
    return data


def installed_at(tv, version: str) -> None:
    folder = tv.ctx.paths.releases / version
    folder.mkdir(parents=True)
    (folder / "bigscreen-suite.pyz").write_bytes(program(version))
    tv.ctx.paths.current.symlink_to(folder)


def publish(server, version: str, healthy: bool = True) -> None:
    server.publish(SUITE, f"v{version}", {f"bigscreen-suite-{version}.pyz": program(version, healthy)})


def test_a_newer_release_is_staged_checked_and_switched_to(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    installed_at(tv, "1.0.0")
    (tv.ctx.paths.releases / "0.9.0").mkdir()
    publish(release_server, "1.1.0")
    assert selfupdate.self_update(tv.ctx) == 0
    assert selfupdate.installed(tv.ctx) == "1.1.0"
    assert tv.ctx.paths.launcher.readlink() == tv.ctx.paths.program
    # The previous release stays for a switch back; older ones go.
    assert sorted(p.name for p in tv.ctx.paths.releases.iterdir()) == ["1.0.0", "1.1.0"]
    record = state.read(tv.ctx.paths.state / "update.json")
    assert record["result"] == "updated from 1.0.0 to 1.1.0"
    # Run again: nothing newer.
    assert selfupdate.self_update(tv.ctx) == 0
    assert "up to date (1.1.0)" in tv.text


def test_a_release_that_fails_its_health_check_is_never_switched_to(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    installed_at(tv, "1.0.0")
    publish(release_server, "1.2.0", healthy=False)
    assert selfupdate.self_update(tv.ctx) == 1
    assert selfupdate.installed(tv.ctx) == "1.0.0"
    assert not (tv.ctx.paths.releases / "1.2.0.new").exists()
    assert state.read(tv.ctx.paths.state / "update.json")["bad"] == ["1.2.0"]
    # The next run skips it rather than trying again.
    assert selfupdate.self_update(tv.ctx) == 0
    assert "1.2.0 failed before and is skipped; staying on 1.0.0" in tv.text


def test_a_switch_that_fails_its_health_check_is_switched_back(tmp_path, release_server, monkeypatch):
    tv = television(tmp_path, release_server)
    installed_at(tv, "1.0.0")
    publish(release_server, "1.3.0")
    answers = iter([True, False])
    monkeypatch.setattr(selfupdate, "healthy", lambda ctx, path, version: next(answers))
    assert selfupdate.self_update(tv.ctx) == 1
    assert selfupdate.installed(tv.ctx) == "1.0.0"
    assert "switched back to 1.0.0" in tv.text


def test_a_first_install_that_fails_its_health_check(tmp_path, release_server, monkeypatch):
    tv = television(tmp_path, release_server)
    answers = iter([True, False])
    monkeypatch.setattr(selfupdate, "healthy", lambda ctx, path, version: next(answers))
    source = tmp_path / "p.pyz"
    source.write_bytes(program("1.0.0"))
    assert selfupdate.place(tv.ctx, source, "1.0.0") is False
    assert "bigscreen-suite 1.0.0 failed its health check" in tv.text


def test_placing_the_running_release_again_only_checks_it(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    installed_at(tv, "1.0.0")
    tv.ctx.paths.bin.mkdir(parents=True)
    tv.ctx.paths.launcher.write_text("someone else's\n")
    assert selfupdate.place(tv.ctx, Path("/nonexistent"), "1.0.0") is True
    assert tv.ctx.paths.launcher.read_text() == "someone else's\n"
    assert "is not the suite's link; left as it is" in tv.text


def test_placing_a_release_preserves_an_existing_launcher_symlink(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    installed_at(tv, "1.0.0")
    tv.ctx.paths.bin.mkdir(parents=True)
    target = tmp_path / "custom-launcher"
    tv.ctx.paths.launcher.symlink_to(target)
    assert selfupdate.place(tv.ctx, Path("/nonexistent"), "1.0.0")
    assert tv.ctx.paths.launcher.readlink() == target
    assert "is not the suite's link" in tv.text


def test_install_with_its_own_program_places_it_first(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    source = tmp_path / "p.pyz"
    source.write_bytes(program("0.0.0.dev0"))
    assert install.install(tv.ctx, "glance", True, source) == 0
    assert tv.ctx.paths.program.exists()
    source.write_bytes(program("9.9.9"))
    tv.ctx.paths.current.unlink()
    assert install.install(tv.ctx, "glance", True, source) == 1


def test_downloads_that_fail_or_do_not_match_are_not_used(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    installed_at(tv, "1.0.0")
    publish(release_server, "1.4.0")
    release_server.releases[SUITE]["v1.4.0"]["bigscreen-suite-1.4.0.pyz"] = b"tampered"
    assert selfupdate.self_update(tv.ctx) == 3
    assert "refused 1.4.0" in tv.text
    del release_server.releases[SUITE]["v1.4.0"]["bigscreen-suite-1.4.0.pyz"]
    assert selfupdate.self_update(tv.ctx) == 1
    assert "could not download 1.4.0" in tv.text
    release_server.latest.pop(SUITE)
    assert selfupdate.self_update(tv.ctx) == 1
    assert "could not look for a new release" in tv.text
    assert selfupdate.installed(tv.ctx) == "1.0.0"


def timers(tv) -> dict[str, str]:
    record = state.read(tv.ctx.paths.state / "timers.json")
    return {row["component"]: f"{row['found']}: {row['action']}" for row in record["timers"]}


def stub_state(tv) -> dict:
    return json.loads((Path(tv.env["STUB_SYSTEMD"]) / "state.json").read_text())


def set_stub(tv, value: dict) -> None:
    (Path(tv.env["STUB_SYSTEMD"]) / "state.json").write_text(json.dumps(value))


def test_timers_follow_each_components_own_setting(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, None, True, None)
    current = stub_state(tv)
    # Glance: switched off in its settings (the unit file is disabled). Ambient: enabled but not
    # running. Assist: its timer file is gone. Bridge: its config says on, the unit was disabled.
    current["enabled"].remove("plasma-glance-update.timer")
    current["enabled"].remove("bigscreen-bridge-update.timer")
    current["active"]["plasma-ambient-update.timer"] = "inactive"
    set_stub(tv, current)
    (tv.ctx.paths.units / "plasma-assist-update.timer").unlink()
    selfupdate.check_timers(tv.ctx)
    found = timers(tv)
    assert found["plasma-glance"] == "off: turned off in Glance Settings; left off"
    assert found["plasma-ambient"] == "on: it was enabled but not running, so it was started"
    assert found["plasma-assist"].startswith("missing: its update timer is not installed")
    assert "releases/latest/download/get.sh | sh" in found["plasma-assist"]
    assert (
        found["bigscreen-bridge"] == "off: its timer was switched off, though its setting says on; left off"
    )
    after = stub_state(tv)
    assert "plasma-glance-update.timer" not in after["enabled"]
    assert "bigscreen-bridge-update.timer" not in after["enabled"]
    assert after["active"]["plasma-ambient-update.timer"] == "active"


def test_a_timer_that_could_not_be_switched_on_is_tried_again_at_night(tmp_path, release_server):
    """The record tells it from one that the owner disabled, which has the same unit state."""
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "bridge,remote,glance", True, None)
    names = ["bigscreen-bridge", "plasma-glance", "bigscreen-suite"]
    record = tv.ctx.paths.state / "install.json"
    assert state.read(record)["auto_update_failed"] == []
    state.write(record, {**state.read(record), "auto_update_failed": names})
    for name in (*names, "bigscreen-remote"):
        tv.ctx.services.disable(f"{name}-update.timer")
    tv.ctx.system.environ["STUB_SYSTEMCTL_FAIL"] = "enable"
    selfupdate.check_timers(tv.ctx)
    assert timers(tv)["bigscreen-bridge"] == "off: it was never switched on, and that failed again"
    assert state.read(record)["auto_update_failed"] == sorted(names)
    del tv.ctx.system.environ["STUB_SYSTEMCTL_FAIL"]
    selfupdate.check_timers(tv.ctx)
    found = timers(tv)
    assert found["bigscreen-bridge"] == "on: it was never switched on, so that was done now"
    assert found["plasma-glance"] == found["bigscreen-bridge"]
    assert found["bigscreen-remote"].startswith("off: turned off")
    assert "bigscreen-suite-update.timer: on: it was never switched on, so that was done now" in tv.lines
    assert stub_state(tv)["enabled"].count("bigscreen-suite-update.timer") == 1
    # From here on one that is off was switched off.
    assert state.read(record)["auto_update_failed"] == []
    tv.ctx.services.disable("bigscreen-bridge-update.timer")
    selfupdate.check_timers(tv.ctx)
    assert timers(tv)["bigscreen-bridge"].startswith("off: its timer was switched off")


def test_a_bridge_turned_off_in_its_config_is_left_off(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "bridge", False, None)
    selfupdate.check_timers(tv.ctx)
    assert timers(tv) == {"bigscreen-bridge": "off: turned off in Bridge Status; left off"}


def test_repairs_that_fail_are_reported(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "glance", True, None)
    current = stub_state(tv)
    current["active"]["plasma-glance-update.timer"] = "inactive"
    set_stub(tv, current)
    tv.ctx.system.environ["STUB_SYSTEMCTL_FAIL"] = "start"
    selfupdate.check_timers(tv.ctx)
    assert timers(tv) == {"plasma-glance": "stopped: starting it failed"}


def test_timers_when_systemctl_cannot_be_asked(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "glance", True, None)
    tv.ctx.system = System(tv.env, run=lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError("systemctl")))
    selfupdate.check_timers(tv.ctx)
    assert timers(tv) == {"plasma-glance": "unknown: systemctl --user could not be asked"}
    assert BY_KEY["glance"].installed(tv.ctx.paths) == "1.0.0"


def test_maintain_updates_then_checks_and_waits_when_busy(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "glance", True, None)
    installed_at(tv, "1.0.0")
    publish(release_server, "1.0.0")
    assert selfupdate.maintain(tv.ctx) == 0
    assert timers(tv) == {"plasma-glance": "on: nothing to do"}
    with state.locked(tv.ctx.paths.state):
        assert selfupdate.maintain(tv.ctx) == selfupdate.BUSY
    assert "waiting: another bigscreen-suite command is running" in tv.text


def test_install_never_replaces_a_newer_suite(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    installed_at(tv, "9.0.0")
    source = tmp_path / "p.pyz"
    source.write_bytes(program("0.0.0.dev0"))
    assert install.install(tv.ctx, "glance", True, source) == 0
    assert selfupdate.installed(tv.ctx) == "9.0.0"
    assert "bigscreen-suite 9.0.0 is installed, newer than this 0.0.0.dev0; left as it is." in tv.text
