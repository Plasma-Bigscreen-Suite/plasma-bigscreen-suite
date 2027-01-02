"""`install` and `status` against fake releases over HTTPS, with a stub systemctl."""

import json
from pathlib import Path

import pytest

from bigscreen_suite import install, state, status
from bigscreen_suite.components import BY_KEY, UsageError
from bigscreen_suite.services.systemd import Systemd
from bigscreen_suite.system import Unit
from tests.component.suite_support import television
from tests.fixtures import releases
from tests.fixtures.releases import ENTRY, flatpak_calls


def test_install_runs_each_components_own_checked_installer(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    assert install.install(tv.ctx, None, True, None) == 0
    runs = tv.installs()
    assert runs == [
        "bigscreen-bridge 1.0.0 args=--version 1.0.0 pin=",
        "bigscreen-remote 1.0.0 args= pin=v1.0.0",
        "plasma-glance 1.0.0 args= pin=v1.0.0",
        "plasma-ambient 1.0.0 args= pin=v1.0.0",
        "plasma-assist 1.0.0 args= pin=v1.0.0",
    ]
    # No application without --apps or --all, and no question asked.
    assert flatpak_calls(tv.env) == []
    # Each component's own timer, and the suite's, are on.
    enabled = json.loads((Path(tv.env["STUB_SYSTEMD"]) / "state.json").read_text())["enabled"]
    for repo in ENTRY:
        assert f"{repo}-update.timer" in enabled
    assert "bigscreen-suite-update.timer" in enabled
    service = (tv.ctx.paths.units / "bigscreen-suite-update.service").read_text()
    assert f"ExecStart=/usr/bin/env python3 {tv.ctx.paths.program} maintain" in service
    # It said what it would do first, and what to do next at the end.
    assert tv.lines[0].startswith("Plasma Bigscreen Suite ")
    assert "Automatic updates: on" in tv.text
    assert "open Remote Settings, Glance Settings, Ambient Settings, Assist Settings" in tv.text
    assert "plasma-assist setup" in tv.text
    assert "is not on PATH" in tv.text
    record = state.read(tv.ctx.paths.state / "install.json")
    assert record["auto_update"] is True
    assert set(record["results"].values()) == {"installed"}


def test_no_auto_update_turns_every_timer_off(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    assert install.install(tv.ctx, "glance", False, None) == 0
    assert tv.installs() == ["plasma-glance 1.0.0 args=--no-auto-update pin=v1.0.0"]
    assert "disable --now bigscreen-suite-update.timer" in " ".join(tv.calls())
    assert "Automatic updates: off" in tv.text
    enabled = json.loads((Path(tv.env["STUB_SYSTEMD"]) / "state.json").read_text())["enabled"]
    assert enabled == ["plasma-glance.service"]


def test_a_second_run_leaves_installed_components_alone(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    assert install.install(tv.ctx, "bridge,glance", True, None) == 0
    tv.lines.clear()
    tv.env["PATH"] = f"{tv.ctx.paths.bin}:{tv.env['PATH']}"
    tv.ctx.system.environ["PATH"] = tv.env["PATH"]
    assert install.install(tv.ctx, "bridge,glance,glance", True, None) == 0
    assert len(tv.installs()) == 2
    assert "plasma-glance 1.0.0 is already installed; left as it is" in tv.text
    assert "is not on PATH" not in tv.text


def test_a_newer_tested_release_is_installed_over_an_older_one(tmp_path, release_server):
    tv = television(tmp_path, release_server, "1.0.0")
    assert install.install(tv.ctx, "ambient", True, None) == 0
    newer = television(tmp_path, release_server, "1.1.0")
    assert install.install(newer.ctx, "ambient", True, None) == 0
    assert BY_KEY["ambient"].installed(newer.ctx.paths) == "1.1.0"


def test_one_failure_does_not_stop_the_others(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    tv.ctx.system.environ["FAKE_FAIL"] = "plasma-ambient"
    assert install.install(tv.ctx, None, True, None) == 1
    assert "plasma-ambient: its installer failed (exit status 4)" in tv.text
    assert "plasma-ambient: failed" in tv.text
    assert BY_KEY["assist"].installed(tv.ctx.paths) == "1.0.0"
    assert "Ambient Settings" not in tv.text


def test_a_tampered_installer_is_never_run(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    files = release_server.releases["plasma-glance"]["v1.0.0"]
    files["get.sh"] = b'#!/bin/sh\necho owned >> "$STUB_SYSTEMD/installs.log"\n'
    # SHA256SUMS still lists the old hash: the download does not match it.
    assert install.install(tv.ctx, "glance", True, None) == 1
    assert tv.installs() == []
    assert "plasma-glance: refused, nothing was run" in tv.text


def test_an_installer_that_matches_sums_but_not_the_tested_hash_is_refused(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    release_server.publish("plasma-glance", "v1.0.0", {"get.sh": b"#!/bin/sh\nexit 0\n"})
    assert install.install(tv.ctx, "glance", True, None) == 1
    assert "does not match its checksum" in tv.text


def test_a_missing_release_is_reported(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    del release_server.releases["plasma-assist"]["v1.0.0"]
    assert install.install(tv.ctx, "assist", True, None) == 1
    assert "plasma-assist: cannot download" in tv.text


def test_the_suite_timer_that_cannot_be_enabled_is_reported(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    tv.ctx.system.environ["STUB_SYSTEMCTL_FAIL"] = "enable"
    assert install.install(tv.ctx, "glance", True, None) == 1
    assert "bigscreen-suite-update.timer could not be enabled" in tv.text


def timers(tv) -> set[str]:
    """The update timers that are on."""
    enabled = json.loads((Path(tv.env["STUB_SYSTEMD"]) / "state.json").read_text())["enabled"]
    return {name.removesuffix("-update.timer") for name in enabled if name.endswith(".timer")}


def test_updates_switched_off_at_install_stay_off_in_the_next(tmp_path, release_server):
    """Measured: the next install without the option turned the suite's timer on again, and said that
    every component's updates are on."""
    tv = television(tmp_path, release_server)
    assert install.install(tv.ctx, "bridge,glance", False, None) == 0
    assert timers(tv) == set()
    tv.lines.clear()
    assert install.install(tv.ctx, "bridge,glance", True, None) == 0
    assert timers(tv) == set()
    assert (
        "Automatic updates: on, but off where they were switched off before: bigscreen-bridge, "
        "plasma-glance, bigscreen-suite." in tv.lines
    )
    assert "    systemctl --user enable --now bigscreen-suite-update.timer" in tv.lines
    # The nightly run that is off leaves the applications alone too.
    assert state.read(tv.ctx.paths.state / "install.json")["auto_update"] is False
    # So does a newer release installed over them; what is new here starts with its updates on.
    newer = television(tmp_path, release_server, "1.1.0")
    assert install.install(newer.ctx, "bridge,glance,ambient", True, None) == 0
    assert BY_KEY["glance"].installed(newer.ctx.paths) == "1.1.0"
    assert newer.installs()[-3:] == [
        "bigscreen-bridge 1.1.0 args=--version 1.1.0 --no-auto-update pin=",
        "plasma-glance 1.1.0 args=--no-auto-update pin=v1.1.0",
        "plasma-ambient 1.1.0 args= pin=v1.1.0",
    ]
    assert timers(newer) == {"plasma-ambient"}
    # Switched on by hand, they are on from then on.
    for name in ("plasma-glance", "bigscreen-suite"):
        newer.ctx.services.enable(f"{name}-update.timer")
    newest = television(tmp_path, release_server, "1.2.0")
    assert install.install(newest.ctx, "bridge,glance", True, None) == 0
    assert timers(newest) == {"plasma-glance", "plasma-ambient", "bigscreen-suite"}
    assert state.read(newest.ctx.paths.state / "install.json")["auto_update"] is True


def test_a_bridge_switched_off_in_its_own_settings_stays_off(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "bridge", True, None)
    config = tv.ctx.paths.home / ".config/bigscreen-bridge/config.json"
    config.write_text('{"update": {"auto": false}}')
    newer = television(tmp_path, release_server, "1.1.0")
    assert install.install(newer.ctx, "bridge", True, None) == 0
    assert json.loads(config.read_text())["update"] == {"auto": False}
    assert timers(newer) == {"bigscreen-suite"}


def test_a_bridge_whose_timer_alone_was_switched_off_keeps_its_setting(tmp_path, release_server):
    """Its installer writes --no-auto-update into its settings. Its updater looks at those too, so
    enabling the timer again would not have brought the updates back."""
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "bridge", True, None)
    config = tv.ctx.paths.home / ".config/bigscreen-bridge/config.json"
    timer = "bigscreen-bridge-update.timer"
    for version, breaks in (("1.1.0", ""), ("1.2.0", "bigscreen-bridge")):
        tv.ctx.services.disable(timer)
        newer = television(tmp_path, release_server, version)
        newer.ctx.system.environ["FAKE_BREAK"] = breaks
        assert install.install(newer.ctx, "bridge", True, None) == (1 if breaks else 0)
        assert newer.installs()[-1].endswith("--no-auto-update pin=")
        assert json.loads(config.read_text()) == {"token": "x", "update": {"auto": True}}
        assert config.stat().st_mode & 0o777 == 0o600
        assert timers(newer) == {"bigscreen-suite"}
        assert f"    systemctl --user enable --now {timer}" in newer.lines
        # What is printed is all it takes.
        newer.ctx.services.enable(timer)
        bridge = BY_KEY["bridge"]
        assert bridge.automatic(newer.ctx.paths, newer.ctx.services.unit(timer))
    # Said for this install, it is the bridge's own setting.
    last = television(tmp_path, release_server, "1.3.0")
    assert install.install(last.ctx, "bridge", False, None) == 0
    assert json.loads(config.read_text())["update"] == {"auto": False}


def broken_off(tmp_path, server, auto_update: bool = True, key: str = "glance"):
    """A first install that ended before its updates were switched on."""
    tv = television(tmp_path, server)
    tv.ctx.system.environ["FAKE_BREAK"] = f"plasma-{key}"
    assert install.install(tv.ctx, key, auto_update, None) == 1
    assert BY_KEY[key].installed(tv.ctx.paths) == "1.0.0"
    assert tv.ctx.services.unit(f"plasma-{key}-update.timer").off
    return tv


@pytest.mark.parametrize("version", ["1.0.0", "1.1.0"])
def test_a_first_install_that_broke_off_is_still_a_first_install(tmp_path, release_server, version):
    broken_off(tmp_path, release_server)
    # One about something else does not forget it.
    assert install.install(television(tmp_path, release_server).ctx, "remote", False, None) == 0
    tv = television(tmp_path, release_server, version)
    assert install.install(tv.ctx, "glance", True, None) == 0
    assert "switched off before: bigscreen-suite." in tv.text, "which was told not to, and not Glance"
    assert timers(tv) == {"plasma-glance"}, "the others were told not to"
    # From here on it is the owner's.
    tv.ctx.services.disable("plasma-glance-update.timer")
    assert install.install(tv.ctx, "glance", True, None) == 0
    assert "plasma-glance" not in timers(tv)


def test_a_first_install_without_updates_that_broke_off_was_an_answer(tmp_path, release_server):
    broken_off(tmp_path, release_server, auto_update=False)
    tv = television(tmp_path, release_server)
    assert install.install(tv.ctx, "glance", True, None) == 0
    assert timers(tv) == set()


def test_an_upgrade_that_broke_off_does_not_forget_what_was_switched_off(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "glance", True, None)
    tv.ctx.services.disable("plasma-glance-update.timer")
    newer = television(tmp_path, release_server, "1.1.0")
    newer.ctx.system.environ["FAKE_BREAK"] = "plasma-glance"
    assert install.install(newer.ctx, "glance", True, None) == 1
    del newer.ctx.system.environ["FAKE_BREAK"]
    assert install.install(newer.ctx, "glance", True, None) == 0
    assert timers(newer) == {"bigscreen-suite"}


def test_an_install_that_was_killed_is_remembered(tmp_path, release_server, monkeypatch):
    tv = television(tmp_path, release_server)
    tv.ctx.system.environ["FAKE_BREAK"] = "plasma-glance"

    def killed(*args):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
        patch.setattr(Systemd, "install_suite", killed)
        install.install(tv.ctx, "glance", True, None)
    again = television(tmp_path, release_server)
    assert install.install(again.ctx, "glance", True, None) == 0
    assert timers(again) == {"plasma-glance", "bigscreen-suite"}


def test_ambients_own_note_of_an_unfinished_install_counts_too(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "ambient", True, None)
    tv.ctx.services.disable("plasma-ambient-update.timer")
    data = BY_KEY["ambient"].data(tv.ctx.paths)
    (data / "unfinished").write_text("")
    (data / "no-auto-update").write_text("")
    assert install.install(tv.ctx, "ambient", True, None) == 0
    assert "plasma-ambient" not in timers(tv), "without updates, as it was told"
    (data / "no-auto-update").unlink()
    assert install.install(tv.ctx, "ambient", True, None) == 0
    assert "plasma-ambient" in timers(tv)


def service(tv, key: str) -> Unit:
    return tv.ctx.services.unit(BY_KEY[key].service)


@pytest.mark.parametrize("key", ["remote", "bridge", "glance"])
def test_what_a_failed_install_left_is_not_called_installed(tmp_path, release_server, key):
    """Measured with Remote 0.11.2 on Python 3.15: its environment was there, its service was not, and
    the second run said `already installed`, `kept`, exit status 0."""
    repo = BY_KEY[key].repo
    tv = television(tmp_path, release_server)
    tv.ctx.system.environ["FAKE_HALF"] = repo
    assert install.install(tv.ctx, key, True, None) == 1
    assert BY_KEY[key].installed(tv.ctx.paths) == "1.0.0"
    tv.lines.clear()
    assert install.install(tv.ctx, key, True, None) == 1, "still not working"
    assert "already installed" not in tv.text
    assert f"{repo} 1.0.0: its files are here but not its service, so it is installed again." in tv.lines
    assert f"{repo}: failed" in tv.lines
    assert len(tv.installs()) == 2
    del tv.ctx.system.environ["FAKE_HALF"]
    assert install.install(tv.ctx, key, True, None) == 0
    assert f"{repo}: installed" in tv.lines
    assert (service(tv, key).enabled, service(tv, key).active) == (True, "active")
    assert repo in timers(tv)


def test_what_a_failed_install_of_a_newer_release_left_is_not_replaced_by_an_older_one(
    tmp_path, release_server
):
    newer = television(tmp_path, release_server, "1.1.0")
    newer.ctx.system.environ["FAKE_HALF"] = "bigscreen-remote"
    assert install.install(newer.ctx, "remote", True, None) == 1
    tv = television(tmp_path, release_server, "1.0.0")
    assert install.install(tv.ctx, "remote", True, None) == 1
    assert len(tv.installs()) == 1
    line = BY_KEY["remote"].one_line(tv.ctx.versions.organization)
    assert (
        "bigscreen-remote 1.1.0: its files are here but not its service, and it is newer than the tested "
        f"1.0.0; install it with its own line: {line}" in tv.lines
    )


def test_an_installed_component_that_does_not_run_is_a_failure(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    assert install.install(tv.ctx, "glance,ambient", True, None) == 0
    path = Path(tv.env["STUB_SYSTEMD"]) / "state.json"
    value = json.loads(path.read_text())
    value["active"]["plasma-glance.service"] = "failed"
    path.write_text(json.dumps(value))
    tv.lines.clear()
    assert install.install(tv.ctx, "glance,ambient", True, None) == 1
    assert (
        "plasma-glance: plasma-glance.service has failed; see journalctl --user -u plasma-glance.service "
        "-n 50, then systemctl --user restart plasma-glance.service" in tv.lines
    )
    assert "plasma-glance: failed" in tv.lines and "plasma-ambient: kept" in tv.lines


def killed_in(tmp_path, server, monkeypatch, only: str, repo: str):
    """An install that is killed while `repo`'s installer runs, before its service is enabled."""
    tv = television(tmp_path, server)
    tv.ctx.system.environ["FAKE_BREAK"] = repo
    script = tv.ctx.system.script

    def killed(*args, **kwargs):
        if script(*args, **kwargs) != 0:
            raise KeyboardInterrupt
        return 0

    monkeypatch.setattr(tv.ctx.system, "script", killed)
    with pytest.raises(KeyboardInterrupt):
        install.install(tv.ctx, only, True, None)
    return television(tmp_path, server)


@pytest.mark.parametrize("by", ["this release", "0.13"])
def test_an_install_that_was_killed_gets_its_service_back(tmp_path, release_server, monkeypatch, by):
    """Measured: the retry said `kept`, and plasma-glance.service stayed disabled."""
    tv = killed_in(tmp_path, release_server, monkeypatch, "bridge,glance", "plasma-glance")
    assert service(tv, "glance").file == "disabled"
    if by != "this release":  # its record says whose timer was not reached, and no more
        path = tv.ctx.paths.state / "install.json"
        state.write(path, {k: v for k, v in state.read(path).items() if k != "unfinished"})
    assert install.install(tv.ctx, "bridge,glance", True, None) == 0
    assert (service(tv, "glance").enabled, service(tv, "glance").active) == (True, "active")
    assert "plasma-glance: its first install did not end; its service is switched on now." in tv.lines
    assert timers(tv) == {"bigscreen-bridge", "plasma-glance", "bigscreen-suite"}
    assert state.read(tv.ctx.paths.state / "install.json")["unfinished"] == []
    # From here on it is the owner's.
    tv.ctx.services.disable("plasma-glance.service")
    assert install.install(tv.ctx, "bridge,glance", True, None) == 0
    assert service(tv, "glance").file == "disabled"


def test_only_what_did_not_end_is_switched_on_after_a_kill(tmp_path, release_server, monkeypatch):
    tv = killed_in(tmp_path, release_server, monkeypatch, "bridge,glance", "plasma-glance")
    tv.ctx.services.disable("bigscreen-bridge.service")
    assert install.install(tv.ctx, "bridge,glance", True, None) == 0
    assert service(tv, "bridge").file == "disabled", "its install had ended, so somebody did that"
    assert (
        "bigscreen-bridge: bigscreen-bridge.service is switched off and stays off; to switch it on: "
        "systemctl --user enable --now bigscreen-bridge.service" in tv.lines
    )


def test_a_service_that_cannot_be_switched_on_is_a_failure(tmp_path, release_server, monkeypatch):
    tv = killed_in(tmp_path, release_server, monkeypatch, "glance", "plasma-glance")
    tv.ctx.system.environ["STUB_SYSTEMCTL_FAIL"] = "enable"
    assert install.install(tv.ctx, "glance", True, None) == 1
    assert "plasma-glance: plasma-glance.service could not be started; see journalctl" in tv.text
    del tv.ctx.system.environ["STUB_SYSTEMCTL_FAIL"]
    assert install.install(tv.ctx, "glance", True, None) == 0
    assert service(tv, "glance").enabled


def test_a_masked_service_stays_masked_after_a_kill(tmp_path, release_server, monkeypatch):
    tv = killed_in(tmp_path, release_server, monkeypatch, "glance", "plasma-glance")
    asked, masked = tv.ctx.system.unit, Unit("masked", "inactive", "masked")
    tv.ctx.system.unit = lambda name: masked if name == "plasma-glance.service" else asked(name)
    assert install.install(tv.ctx, "glance", True, None) == 0
    assert "--user enable --now plasma-glance.service" not in tv.calls()
    assert "plasma-glance.service is switched off and stays off" in tv.text


def test_no_auto_update_over_what_is_installed_switches_it_off(tmp_path, release_server):
    """Measured: it said that no component's timer is on, and three were."""
    tv = television(tmp_path, release_server)
    assert install.install(tv.ctx, None, True, None) == 0
    assert len(timers(tv)) == 6
    tv.lines.clear()
    assert install.install(tv.ctx, None, False, None) == 0
    assert len(tv.installs()) == 5, "every one was kept"
    assert timers(tv) == set()
    assert "Automatic updates: off (--no-auto-update): no component's timer and not the suite's." in tv.lines
    config = tv.ctx.paths.home / ".config/bigscreen-bridge/config.json"
    assert json.loads(config.read_text()) == {"token": "x", "update": {"auto": False}}
    assert config.stat().st_mode & 0o777 == 0o600
    # As after a first install with the option: it stays so.
    assert install.install(tv.ctx, None, True, None) == 0
    assert timers(tv) == set()


def test_no_auto_update_also_holds_when_the_installer_fails(tmp_path, release_server):
    install.install(television(tmp_path, release_server).ctx, "glance", True, None)
    tv = television(tmp_path, release_server, "1.1.0")
    tv.ctx.system.environ["FAKE_FAIL"] = "plasma-glance"
    assert install.install(tv.ctx, "glance", False, None) == 1
    assert BY_KEY["glance"].installed(tv.ctx.paths) == "1.0.0"
    assert timers(tv) == set()


def test_a_timer_that_cannot_be_switched_off_is_said(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "glance", True, None)
    tv.ctx.system.environ["STUB_SYSTEMCTL_FAIL"] = "disable"
    assert install.install(tv.ctx, "glance", False, None) == 1
    assert (
        "plasma-glance: its automatic updates are still on: plasma-glance-update.timer could not be "
        "switched off; try: systemctl --user disable --now plasma-glance-update.timer" in tv.lines
    )
    assert "plasma-glance: failed" in tv.lines


def test_no_auto_update_for_some_names_the_others_that_stay_on(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    releases.system_vacuumtube(tv.env)
    install.install(tv.ctx, "bridge,glance,ambient,vacuumtube", True, None)
    tv.ctx.services.disable("plasma-ambient-update.timer")
    tv.lines.clear()
    assert install.install(tv.ctx, "glance", False, None) == 0
    assert timers(tv) == {"bigscreen-bridge", "vacuumtube-bridge"}
    assert (
        "Automatic updates: off (--no-auto-update) for what was chosen and for the suite. Still on for "
        "bigscreen-bridge, vacuumtube, which were not chosen; to switch those off too:" in tv.lines
    )
    assert "    bigscreen-suite install --no-auto-update --only bridge,vacuumtube" in tv.lines
    assert "no component's timer" not in tv.text
    assert install.install(tv.ctx, "bridge,vacuumtube", False, None) == 0
    assert timers(tv) == set()


def test_a_vacuumtube_timer_that_cannot_be_switched_off_is_said(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    releases.system_vacuumtube(tv.env)
    install.install(tv.ctx, "vacuumtube", True, None)
    tv.ctx.system.environ["STUB_SYSTEMCTL_FAIL"] = "disable"
    assert install.install(tv.ctx, "vacuumtube", False, None) == 1
    assert "vacuumtube: failed" in tv.lines
    assert "vacuumtube-bridge-update.timer could not be switched off" in tv.text


def older_record(tv, **values) -> None:
    """install.json as 0.13.0 and older wrote it, with every timer off."""
    path = tv.ctx.paths.state / "install.json"
    record = {k: v for k, v in state.read(path).items() if k != "auto_update_failed"}
    state.write(path, {**record, "auto_update": True, **values})
    for name in ("bigscreen-suite", "plasma-glance"):
        tv.ctx.services.disable(f"{name}-update.timer")


def stamp(tv, name: str) -> None:
    """What systemd leaves when it starts a timer with Persistent=true."""
    path = tv.ctx.paths.data / f"systemd/timers/stamp-{name}-update.timer"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch()


def test_an_older_record_without_a_sign_that_a_timer_was_ever_on(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "glance", True, None)
    older_record(tv, results={"plasma-glance": "failed"})
    assert install.install(tv.ctx, "glance", True, None) == 0
    assert timers(tv) == {"bigscreen-suite", "plasma-glance"}


@pytest.mark.parametrize("sign", ["option", "stamp", "nightly"])
def test_an_older_record_with_a_sign_that_somebody_switched_off(tmp_path, release_server, sign):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "glance", True, None)
    # Of a component that did not fail, a timer that is off is a sign by itself.
    older_record(tv, auto_update=sign != "option")
    if sign == "stamp":
        stamp(tv, "bigscreen-suite")
    if sign == "nightly":
        state.write(tv.ctx.paths.state / "timers.json", {"timers": []})
    assert install.install(tv.ctx, "glance", True, None) == 0
    assert timers(tv) == set()


def test_an_older_failure_of_a_component_whose_timer_had_been_on(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "glance", True, None)
    older_record(tv, results={"plasma-glance": "failed"})
    stamp(tv, "plasma-glance")
    assert install.install(tv.ctx, "glance", True, None) == 0
    assert timers(tv) == {"bigscreen-suite"}


def test_a_masked_timer_is_switched_off_and_a_missing_one_is_not(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "glance,ambient", True, None)
    (tv.ctx.paths.units / "plasma-ambient-update.timer").unlink()
    asked = tv.ctx.system.unit
    masked = Unit("masked", "inactive", "masked")
    newer = television(tmp_path, release_server, "1.1.0")
    newer.ctx.system.unit = lambda name: masked if name == "plasma-glance-update.timer" else asked(name)
    install.install(newer.ctx, "glance,ambient", True, None)
    assert newer.installs()[-2:] == [
        "plasma-glance 1.1.0 args=--no-auto-update pin=v1.1.0",
        "plasma-ambient 1.1.0 args= pin=v1.1.0",
    ]


def test_a_first_install_of_ambient_without_updates_that_broke_off_is_remembered(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    data = tv.ctx.paths.data / "plasma-ambient"
    data.mkdir(parents=True)
    (data / "no-auto-update").write_text("")
    assert install.install(tv.ctx, "ambient", True, None) == 0
    assert tv.installs() == ["plasma-ambient 1.0.0 args=--no-auto-update pin=v1.0.0"]
    assert timers(tv) == {"bigscreen-suite"}


def test_a_suite_timer_that_could_not_be_enabled_was_not_switched_off(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    tv.ctx.system.environ["STUB_SYSTEMCTL_FAIL"] = "enable"
    assert install.install(tv.ctx, "glance", True, None) == 1
    del tv.ctx.system.environ["STUB_SYSTEMCTL_FAIL"]
    assert install.install(tv.ctx, "glance", True, None) == 0
    assert "bigscreen-suite" in timers(tv)
    # From here on a timer that is off is off because somebody wanted it.
    tv.ctx.services.disable("bigscreen-suite-update.timer")
    assert install.install(tv.ctx, "glance", True, None) == 0
    assert "bigscreen-suite" not in timers(tv)


@pytest.mark.parametrize("verb", ["disable", "daemon-reload"])
def test_changed_timer_settings_can_be_retried_after_systemctl_fails(tmp_path, release_server, verb):
    tv = television(tmp_path, release_server)
    assert install.install(tv.ctx, "glance", True, None) == 0
    tv.ctx.system.environ["STUB_SYSTEMCTL_FAIL"] = verb
    assert install.install(tv.ctx, "glance", False, None) == 1
    assert verb in tv.text
    del tv.ctx.system.environ["STUB_SYSTEMCTL_FAIL"]
    assert install.install(tv.ctx, "glance", False, None) == 0
    assert tv.ctx.system.unit("bigscreen-suite-update.timer").file == "disabled"


@pytest.mark.parametrize(
    ("only", "apps", "message"),
    [("tv", None, "unknown component or application 'tv'"), (None, "bridge", "bridge is not an application")],
)
def test_unknown_names_are_refused(tmp_path, release_server, only, apps, message):
    tv = television(tmp_path, release_server)
    with pytest.raises(UsageError, match=message):
        install.install(tv.ctx, only, True, None, apps)
    assert tv.installs() == []


def test_status_reads_each_components_own_records(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, None, True, None)
    paths = tv.ctx.paths
    state.write(
        BY_KEY["glance"].data(paths) / "update-state.json",
        {"checked": "2026-12-06T04:41:00Z", "result": "up to date", "staged": "", "reason": ""},
    )
    state.write(
        BY_KEY["ambient"].data(paths) / "update-state.json",
        {"checked": "2026-12-06T04:51:00Z", "result": "staged", "staged": "v1.1.0", "reason": "busy"},
    )
    state.write(
        BY_KEY["assist"].data(paths) / "state/update.json",
        {
            "checked": "t",
            "result": "staged",
            "message": "waits",
            "staged": {"version": "1.1.0", "reason": "busy"},
        },
    )
    state.write(BY_KEY["bridge"].data(paths) / "update-state.json", {"failed": "1.0.1"})
    state.write(paths.state / "update.json", {"checked": "t2", "result": "up to date (1.0.0)"})
    tv.lines.clear()
    assert status.status(tv.ctx, False) == 0
    assert "plasma-glance 1.0.0 (tested 1.0.0): service active, updates on" in tv.text
    assert "last update 2026-12-06T04:41:00Z: up to date" in tv.text
    assert "staged: v1.1.0 (busy)" in tv.text
    assert "staged: 1.1.0 (busy)" in tv.text
    assert "last update (time not recorded): release 1.0.1 failed and is skipped" in tv.text
    assert "last run t2: up to date (1.0.0)" in tv.text
    assert "ha-bigscreen-bridge: installed in Home Assistant through HACS (tested release 0.7.0)" in tv.text

    tv.lines.clear()
    status.status(tv.ctx, True)
    report = json.loads(tv.text)
    assert report["suite"]["updates"] == "on"
    rows = {row["component"]: row for row in report["components"]}
    assert rows["plasma-assist"]["result"] == "staged waits"


def test_status_of_a_television_without_the_suite(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    state.write(BY_KEY["glance"].data(tv.ctx.paths) / "update-state.json", {})
    (BY_KEY["glance"].data(tv.ctx.paths) / "releases/1.0.0").mkdir(parents=True)
    (BY_KEY["glance"].data(tv.ctx.paths) / "current").symlink_to("releases/1.0.0")
    assert status.status(tv.ctx, False) == 0
    assert "updates missing (bigscreen-suite-update.timer)" in tv.lines[0]
    assert "plasma-glance 1.0.0 (tested 1.0.0): service inactive, updates missing" in tv.text
    assert "plasma-assist: not installed (tested release 1.0.0)" in tv.text
    assert "last update" not in tv.text


def test_status_when_systemctl_cannot_be_asked(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "glance", True, None)
    tv.ctx.system.environ["PATH"] = str(tmp_path / "nothing")
    tv.lines.clear()
    status.status(tv.ctx, False)
    assert "plasma-glance 1.0.0 (tested 1.0.0): service unknown, updates unknown" in tv.text
