"""`doctor`: each problem televisions have had is found, with its fix; a healthy one is quiet."""

import json
import os
from pathlib import Path

from bigscreen_suite import doctor, install, state
from bigscreen_suite.components import BY_KEY
from bigscreen_suite.system import Unit
from tests.component.suite_support import television


def stub(tv) -> Path:
    return Path(tv.env["STUB_SYSTEMD"])


def edit_stub(tv, change) -> None:
    path = stub(tv) / "state.json"
    value = json.loads(path.read_text())
    change(value)
    path.write_text(json.dumps(value))


def bridge_sees(tv, components) -> None:
    diagnostics = {} if components is None else {"components": components}
    (stub(tv) / "bridge-status.json").write_text(json.dumps({"snapshot": {}, "diagnostics": diagnostics}))


def everything(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, None, True, None)
    # The suite's own program, as get.sh leaves it.
    folder = tv.ctx.paths.releases / "1.0.0"
    folder.mkdir(parents=True)
    tv.ctx.paths.current.symlink_to(folder)
    tv.lines.clear()
    return tv


def test_a_healthy_television(tmp_path, release_server):
    tv = everything(tmp_path, release_server)
    bridge_sees(tv, {key: {"present": True} for key in ("glance", "ambient", "assist")})
    (BY_KEY["assist"].data(tv.ctx.paths) / BY_KEY["assist"].overlay).parent.mkdir(parents=True)
    (BY_KEY["assist"].data(tv.ctx.paths) / BY_KEY["assist"].overlay).touch()
    assert doctor.doctor(tv.ctx) == 0
    assert tv.lines == ["No problems found."]
    assert any("busctl --user --json=short call org.bigscreen.Bridge" in c for c in tv.calls())


def test_timers_services_and_the_bridge(tmp_path, release_server):
    tv = everything(tmp_path, release_server)
    bridge_sees(tv, {"glance": {"present": True}, "ambient": {"present": False}})

    def change(value):
        value["enabled"].remove("plasma-glance-update.timer")
        value["enabled"].remove("bigscreen-bridge-update.timer")
        value["enabled"].remove("bigscreen-suite-update.timer")
        value["active"]["plasma-ambient.service"] = "failed"
        value["active"]["plasma-glance.service"] = "activating"

    edit_stub(tv, change)
    (tv.ctx.paths.units / "plasma-assist-update.timer").unlink()
    state.write(tv.ctx.paths.state / "update.json", {"bad": ["1.0.1"]})
    assert doctor.doctor(tv.ctx) == 1
    text = tv.text
    assert "warning: plasma-glance: automatic updates are off (turned off in Glance Settings" in text
    assert "systemctl --user enable --now plasma-glance-update.timer" in text
    assert "problem: bigscreen-bridge: its setting says automatic updates are on but" in text
    assert "problem: plasma-assist: its update timer is missing" in text
    assert "problem: plasma-ambient: plasma-ambient.service has failed; see journalctl" in text
    assert "warning: plasma-glance: plasma-glance.service is activating" in text
    # Assist runs and the bridge's report has no row for it; Ambient has failed, so no row is due.
    assert "problem: plasma-assist: the bridge does not see it on the session bus" in text
    assert "plasma-ambient: the bridge does not see it" not in text
    assert "plasma-glance: the bridge does not see it" not in text
    assert "warning: bigscreen-suite: its own updates are off" in text
    assert "warning: bigscreen-suite: release 1.0.1 failed its health check" in text
    assert "its overlay is not installed" in text


def test_a_bridge_that_does_not_answer_or_predates_components(tmp_path, release_server):
    tv = everything(tmp_path, release_server)
    (tv.ctx.paths.units / "bigscreen-suite-update.timer").unlink()
    assert doctor.doctor(tv.ctx) == 1
    assert "problem: bigscreen-bridge: its status cannot be read on the session bus" in tv.text
    assert "problem: bigscreen-suite: bigscreen-suite-update.timer is missing" in tv.text
    tv.lines.clear()
    bridge_sees(tv, None)
    doctor.doctor(tv.ctx)
    assert "this bridge does not know the components yet" in tv.text
    tv.lines.clear()
    for reply in ("[1]", "not json"):
        tv.lines.clear()
        (stub(tv) / "bridge-status.json").write_text(reply)
        doctor.doctor(tv.ctx)
        assert "its status cannot be read" in tv.text


def test_folders_and_secrets_others_can_read(tmp_path, release_server):
    tv = everything(tmp_path, release_server)
    bridge = BY_KEY["bridge"].config(tv.ctx.paths)
    bridge.chmod(0o755)
    (bridge / "config.json").chmod(0o644)
    assist = BY_KEY["assist"].config(tv.ctx.paths)
    assist.mkdir(mode=0o700)
    (assist / "credentials.json").write_text("{}")
    (assist / "credentials.json").chmod(0o640)
    doctor.doctor(tv.ctx)
    assert f"{bridge} can be read by other users; fix: chmod 700 {bridge}" in tv.text
    assert f"fix: chmod 600 {bridge / 'config.json'}" in tv.text
    assert f"fix: chmod 600 {assist / 'credentials.json'}" in tv.text
    assert f"chmod 700 {assist}" not in tv.text


def test_folders_owned_by_someone_else(tmp_path, release_server, monkeypatch):
    tv = everything(tmp_path, release_server)
    owner = os.getuid()
    monkeypatch.setattr(doctor.os, "getuid", lambda: owner + 1)
    doctor.doctor(tv.ctx)
    glance = BY_KEY["glance"].data(tv.ctx.paths)
    assert f"{glance} belongs to user id {owner}, not to you (was an installer run with sudo?)" in tv.text
    bridge = BY_KEY["bridge"].config(tv.ctx.paths)
    assert f"{bridge} belongs to user id {owner}" in tv.text
    assert "can be read by other users" not in tv.text


def test_programs_built_for_a_newer_qt(tmp_path, release_server):
    tv = everything(tmp_path, release_server)
    libs = tmp_path / "lib"
    libs.mkdir()
    (libs / "libQt6Core.so.6.8.2").touch()
    (libs / "libQt6Core.so.6").symlink_to("libQt6Core.so.6.8.2")
    tv.ctx.libdirs = (str(tmp_path / "none"), str(libs))
    for key, qt in (("glance", "6.11.1"), ("ambient", "6.8.2")):
        info = BY_KEY[key].data(tv.ctx.paths) / BY_KEY[key].build_info
        info.write_text(f"version=1.0.0\nqt={qt}\narch=x86_64\n")
    assert doctor.runtime_qt(tv.ctx) == "6.8.2"
    doctor.doctor(tv.ctx)
    assert (
        "problem: plasma-glance: its programs were built for Qt 6.11.1 but this television has Qt 6.8.2"
        in tv.text
    )
    assert "plasma-ambient: its programs were built" not in tv.text
    (libs / "libQt6Core.so.6").unlink()
    (libs / "libQt6Core.so.6").symlink_to("libQt6Core.so.6.x")
    (libs / "libQt6Core.so.6.x").touch()
    assert doctor.runtime_qt(tv.ctx) is None
    tv.ctx.libdirs = ()
    assert doctor.runtime_qt(tv.ctx) is None


def test_nothing_installed_is_no_problem(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    assert doctor.doctor(tv.ctx) == 0
    assert tv.lines == ["No problems found."]


def test_a_service_that_does_not_start_at_login(tmp_path, release_server):
    """Measured after an install that was killed: disabled, running all the same, `No problems found.`"""
    tv = everything(tmp_path, release_server)
    bridge_sees(tv, {key: {"present": True} for key in ("glance", "ambient", "assist")})

    def change(value):
        value["enabled"].remove("plasma-glance.service")
        value["enabled"].remove("plasma-ambient.service")
        value["active"]["plasma-ambient.service"] = "inactive"

    edit_stub(tv, change)
    found = {(f[1], f.code): f for f in doctor.diagnose(tv.ctx)}
    for repo, now in (("plasma-glance", "active"), ("plasma-ambient", "inactive")):
        finding = found[repo, "service.disabled"]
        enable = f"systemctl --user enable --now {repo}.service"
        assert finding[2] == (
            f"{repo}.service is switched off, so it does not start when you log in (now it is {now}); "
            f"to switch it on: {enable}"
        )
        assert finding.as_json()["remedy"]["lines"] == [enable]
    assert ("plasma-ambient", "service.not-running") not in found


def test_a_component_that_was_not_installed_completely(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    tv.ctx.system.environ["FAKE_HALF"] = "bigscreen-remote"
    install.install(tv.ctx, "remote", True, None)
    tv.lines.clear()
    assert doctor.doctor(tv.ctx) == 1
    assert (
        "problem: bigscreen-remote: its files are here but bigscreen-remote.service is not: its "
        "installation did not end; run it again: bigscreen-suite install --only remote" in tv.lines
    )
    assert "start it" not in tv.text and "its update timer is missing" not in tv.text


def test_an_assist_without_its_overlay_is_told_what_brings_it_back(tmp_path, release_server):
    """Its installer does nothing for a release that is installed already, so running it again did not."""
    tv = everything(tmp_path, release_server)
    again = "bigscreen-suite uninstall --only assist && bigscreen-suite install --only assist"

    def finding():
        return next(f for f in doctor.diagnose(tv.ctx) if f.code == "binary.no-overlay")

    assert finding()[2].endswith(f"then remove it and install it again (its settings stay): {again}")
    assert finding().as_json()["remedy"]["lines"] == [again]
    tv.ctx.services.disable("plasma-assist-update.timer")
    off = "systemctl --user disable --now plasma-assist-update.timer"
    assert finding()[2].endswith(f"{again}; that switches its updates on, so then: {off}")
    assert finding().as_json()["remedy"]["lines"] == [again, off]


def test_what_an_install_of_a_newer_release_left_needs_its_own_line(tmp_path, release_server):
    newer = television(tmp_path, release_server, "1.1.0")
    newer.ctx.system.environ["FAKE_HALF"] = "bigscreen-remote"
    install.install(newer.ctx, "remote", True, None)
    tv = television(tmp_path, release_server, "1.0.0")
    (finding,) = [f for f in doctor.diagnose(tv.ctx) if f.code == "service.missing"]
    line = BY_KEY["remote"].one_line(tv.ctx.versions.organization)
    assert finding.as_json()["remedy"]["lines"] == [line], "the suite installs no older release over it"


def test_a_masked_service_is_unmasked_first(tmp_path, release_server):
    tv = everything(tmp_path, release_server)
    asked, masked = tv.ctx.system.unit, Unit("masked", "inactive", "masked")
    tv.ctx.system.unit = lambda name: masked if name == "plasma-glance.service" else asked(name)
    (finding,) = [f for f in doctor.diagnose(tv.ctx) if f.code == "service.disabled"]
    assert finding.as_json()["remedy"]["lines"] == [
        "systemctl --user unmask plasma-glance.service",
        "systemctl --user enable --now plasma-glance.service",
    ]
