"""`update` asks the components' own updaters; `uninstall` runs their own uninstallers."""

import json
from pathlib import Path

import pytest

from bigscreen_suite import install, manage, state
from bigscreen_suite.components import BY_KEY
from tests.component.suite_support import television


def test_update_starts_each_installed_components_own_updater(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "glance,assist", True, None)
    tv.lines.clear()
    assert manage.update(tv.ctx, None) == 0
    calls = tv.calls()
    assert "--user start --no-block plasma-glance-update.service" in calls
    assert "--user start --no-block plasma-assist-update.service" in calls
    assert "--user start --no-block bigscreen-suite-update.service" in calls
    assert not any("plasma-ambient-update" in c for c in calls)
    assert "plasma-glance: its own updater is running (plasma-glance-update.service)" in tv.text
    assert "bigscreen-suite: its updater is running" in tv.text


def test_update_reports_what_could_not_be_started(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "glance,assist", True, None)
    (tv.ctx.paths.units / "plasma-assist-update.service").unlink()
    tv.ctx.system.environ["STUB_SYSTEMCTL_FAIL"] = "start"
    tv.lines.clear()
    assert manage.update(tv.ctx, None) == 1
    assert "plasma-assist: plasma-assist-update.service is missing" in tv.text
    assert "plasma-glance: plasma-glance-update.service could not be started" in tv.text
    assert "bigscreen-suite: its updater could not be started" in tv.text


def test_update_without_the_suite_units_runs_the_suites_update_itself(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    release_server.latest.pop("plasma-bigscreen-suite", None)
    assert manage.update(tv.ctx, None) == 1
    assert "bigscreen-suite: could not look for a new release" in tv.text
    assert manage.update(tv.ctx, "glance") == 0


def test_update_waits_while_another_command_runs(tmp_path, release_server):
    # Updating an application downloads and installs it, which the lock holder may be doing too.
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "glance,stremio-tv", True, None)
    before = tv.calls()
    with state.locked(tv.ctx.paths.state), pytest.raises(state.Busy):
        manage.update(tv.ctx, "glance,stremio-tv")
    assert tv.calls() == before


def test_uninstall_runs_each_components_own_uninstaller_and_removes_the_suite(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, None, True, None)
    tv.ctx.paths.current.parent.mkdir(parents=True, exist_ok=True)
    tv.ctx.paths.bin.mkdir(parents=True, exist_ok=True)
    tv.ctx.paths.launcher.symlink_to(tv.ctx.paths.program)
    tv.lines.clear()
    assert manage.uninstall(tv.ctx, None) == 0
    runs = tv.installs()[-4:]
    assert runs == [
        "plasma-assist 1.0.0 args=--uninstall pin=",
        "plasma-ambient 1.0.0 args=--uninstall pin=",
        "plasma-glance 1.0.0 args=--uninstall pin=",
        # Bigscreen Remote's own uninstall.sh, kept in its data folder.
        "bigscreen-remote 1.0.0 args= pin=",
    ]
    for key in ("remote", "glance", "ambient", "assist"):
        assert BY_KEY[key].installed(tv.ctx.paths) is None
    assert "bigscreen-bridge has no uninstaller; to remove it: systemctl --user disable --now" in tv.text
    assert BY_KEY["bridge"].installed(tv.ctx.paths) == "1.0.0"
    assert not tv.ctx.paths.suite.exists()
    assert not tv.ctx.paths.launcher.is_symlink()
    assert not (tv.ctx.paths.units / "bigscreen-suite-update.timer").exists()
    assert "Settings in ~/.config (and the applications' data in ~/.var/app) were kept." in tv.text


def test_uninstall_of_some_components_keeps_the_suite(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "glance,ambient", True, None)
    tv.ctx.system.environ["FAKE_FAIL"] = "plasma-ambient"
    assert manage.uninstall(tv.ctx, "ambient,assist") == 1
    assert "plasma-ambient: its uninstaller failed (exit status 4)" in tv.text
    assert tv.ctx.paths.suite.exists()
    assert (tv.ctx.paths.units / "bigscreen-suite-update.timer").exists()
    enabled = json.loads((Path(tv.env["STUB_SYSTEMD"]) / "state.json").read_text())["enabled"]
    assert "plasma-glance-update.timer" in enabled
