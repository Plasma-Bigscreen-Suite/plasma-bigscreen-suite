"""`install` and `status` against fake releases over HTTPS, with a stub systemctl."""

import json
from pathlib import Path

import pytest

from bigscreen_suite import install, state, status
from bigscreen_suite.components import BY_KEY, UsageError
from bigscreen_suite.system import Unit
from tests.component.suite_support import television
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
