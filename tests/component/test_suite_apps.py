"""The applications against fake releases over HTTPS, with stub flatpak and systemctl: Stremio TV's
bundle, Couchside's signed repository, VacuumTube's real installer, Flimmer from upstream, and
what Bigscreen Remote needs from root."""

import json
import sys
from pathlib import Path

from bigscreen_suite import apps, doctor, flatpak, install, manage, selfupdate, state, status, versions
from bigscreen_suite.apps import BY_KEY as APP
from bigscreen_suite.components import BY_KEY
from bigscreen_suite.instructions import UINPUT_RULE
from tests.component.suite_support import television
from tests.fixtures import releases
from tests.fixtures.releases import FLIMMER, STREMIO, flatpak_calls, flatpak_state

VACUUMTUBE = "rocks.shy.VacuumTube"
COUCHSIDE = "io.github.shreyasajj.Couchside"


def changes(tv) -> list[str]:
    """The flatpak calls that change something (not info and remotes, which only read)."""
    return [c for c in flatpak_calls(tv.env) if not c.startswith(("flatpak info ", "flatpak remotes "))]


def enabled(tv) -> list[str]:
    return json.loads((Path(tv.env["STUB_SYSTEMD"]) / "state.json").read_text())["enabled"]


def with_flimmer(tv, server, version="1.0.0"):
    """The tested set as it will be once upstream Flimmer has a release pinned."""
    text = releases.publish_components(server) + "\n" + "\n".join(releases.publish_flimmer(server, version))
    tv.ctx.versions = versions.load(text)


# Stremio TV: a bundle, checked against versions.toml (its releases have no SHA256SUMS).


def test_stremio_tv_is_installed_for_this_user_from_its_checked_bundle(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    assert install.install(tv.ctx, "stremio-tv", True, None) == 0
    assert tv.installs() == [], "no component without them being asked for"
    calls = changes(tv)
    assert calls[0] == f"flatpak remote-add --user --if-not-exists flathub {flatpak.FLATHUB}"
    assert calls[1].startswith("flatpak install --user -y --noninteractive --or-update --bundle ")
    assert calls[1].endswith("stremio-tv-" + apps.architecture(tv.ctx.machine) + ".flatpak")
    assert flatpak_state(tv.env)["user"][STREMIO]["version"] == "1.0.0"
    assert flatpak_state(tv.env)["remotes"]["flathub"]["gpg"] is True
    assert "stremio-tv 1.0.0: its Flatpak bundle, checked against the checksum in versions.toml" in tv.text
    assert "stremio-tv: installed" in tv.text
    assert state.read(tv.ctx.paths.state / "install.json")["apps"] == ["stremio-tv"]
    tv.lines.clear()
    assert install.install(tv.ctx, "stremio-tv", True, None) == 0
    assert "stremio-tv 1.0.0 is already installed; left as it is." in tv.text
    assert len([c for c in flatpak_calls(tv.env) if " install " in f" {c} "]) == 1


def test_a_bundle_that_does_not_match_its_pin_is_never_installed(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    for name in ("stremio-tv-x86_64.flatpak", "stremio-tv-aarch64.flatpak"):
        release_server.releases["stremio-tv"]["v1.0.0"][name] = releases.bundle("evil.App", "6.6.6")
    assert install.install(tv.ctx, None, True, None, "stremio-tv") == 1
    assert "stremio-tv: refused, nothing was installed: " in tv.text
    assert "does not match its pinned checksum" in tv.text
    assert not any(" install " in f" {c} " for c in flatpak_calls(tv.env))
    assert not list((tv.ctx.paths.suite / "download").iterdir()), "nothing is left behind"


def test_a_bundle_that_cannot_be_installed_or_downloaded(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    tv.ctx.system.environ["STUB_FLATPAK_FAIL"] = "remote-add"
    assert install.install(tv.ctx, "stremio-tv", True, None) == 1
    assert "Flathub could not be added for this user" in tv.text
    tv.ctx.system.environ["STUB_FLATPAK_FAIL"] = "install"
    assert install.install(tv.ctx, "stremio-tv", True, None) == 1
    assert "stremio-tv: flatpak install failed (exit status 1)" in tv.text
    tv.ctx.system.environ["STUB_FLATPAK_FAIL"] = ""
    del release_server.releases["stremio-tv"]["v1.0.0"]
    assert install.install(tv.ctx, "stremio-tv", True, None) == 1
    assert "stremio-tv: cannot download " in tv.text


def test_a_bundle_for_an_architecture_without_a_pin(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    tv.ctx.machine = "riscv64"
    assert install.install(tv.ctx, "stremio-tv", True, None) == 1
    assert (
        "versions.toml pins no stremio-tv-riscv64.flatpak, so there is nothing checked for riscv64" in tv.text
    )
    assert changes(tv) == []


def test_architecture_names():
    assert [apps.architecture(m) for m in ("x86_64", "AMD64", "arm64", "aarch64")] == [
        "x86_64",
        "x86_64",
        "aarch64",
        "aarch64",
    ]


def test_an_installed_bundle_follows_the_tested_release(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "stremio-tv", True, None)
    newer = television(tmp_path / "newer", release_server, version="1.1.0")
    tv.ctx.versions = newer.ctx.versions
    assert doctor.doctor(tv.ctx) == 0
    assert "warning: stremio-tv: 1.0.0 is installed and the tested release is 1.1.0" in tv.text
    tv.lines.clear()
    assert manage.update(tv.ctx, "stremio-tv") == 0
    assert "stremio-tv: 1.0.0 is installed, the tested release is 1.1.0" in tv.text
    assert flatpak_state(tv.env)["user"][STREMIO]["version"] == "1.1.0"
    tv.lines.clear()
    assert manage.update(tv.ctx, "stremio-tv") == 0
    assert "stremio-tv: at the tested release or newer; nothing to do" in tv.text
    # A failed update says so.
    tv.ctx.versions = television(tmp_path / "newest", release_server, version="1.2.0").ctx.versions
    tv.ctx.system.environ["STUB_FLATPAK_FAIL"] = "install"
    assert manage.update(tv.ctx, "stremio-tv") == 1


def test_the_nightly_run_moves_bundles_only_when_updates_are_on(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "stremio-tv", False, None)
    tv.ctx.versions = television(tmp_path / "newer", release_server, version="1.1.0").ctx.versions
    assert selfupdate.follow_apps(tv.ctx) == 0
    assert flatpak_state(tv.env)["user"][STREMIO]["version"] == "1.0.0"
    record = state.read(tv.ctx.paths.state / "install.json")
    state.write(tv.ctx.paths.state / "install.json", {**record, "auto_update": True})
    assert selfupdate.follow_apps(tv.ctx) == 0
    assert flatpak_state(tv.env)["user"][STREMIO]["version"] == "1.1.0"
    tv.ctx.versions = television(tmp_path / "newest", release_server, version="1.2.0").ctx.versions
    tv.ctx.system.environ["STUB_FLATPAK_FAIL"] = "install"
    assert selfupdate.follow_apps(tv.ctx) == 1


def test_a_bundle_installed_by_hand_without_a_version_is_left_alone(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    releases.set_flatpak(
        tv.env, {"user": {STREMIO: {"version": "", "origin": "x"}}, "system": {}, "remotes": {}}
    )
    assert APP["stremio-tv"].installed(tv.ctx) == "unknown"
    assert install.install(tv.ctx, "stremio-tv", True, None) == 0
    assert "stremio-tv unknown is already installed; left as it is." in tv.text
    assert APP["stremio-tv"].follow(tv.ctx) is None


# Flimmer: upstream, no release yet.


def test_flimmer_without_an_upstream_release_is_explained_and_nothing_is_done(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    assert install.install(tv.ctx, "flimmer", True, None) == 0
    assert "flimmer: no release pinned, nothing to install (see below)" in tv.text
    assert "flimmer: upstream (https://github.com/jclsn/flimmer) has published no release yet" in tv.text
    assert "flimmer: not available" in tv.text
    assert changes(tv) == []
    tv.lines.clear()
    assert status.status(tv.ctx, False) == 0
    assert "flimmer: not installed (no release pinned)" in tv.text
    assert apps.FLIMMER_BRIDGE in tv.text


def test_flimmer_once_upstream_has_a_release_comes_from_upstream(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    with_flimmer(tv, release_server)
    assert install.install(tv.ctx, "flimmer", True, None) == 0
    arch = apps.architecture(tv.ctx.machine)
    assert f"/jclsn/flimmer/releases/download/v1.0.0/flimmer-1.0.0-{arch}.flatpak" in release_server.requests
    assert flatpak_state(tv.env)["user"][FLIMMER]["version"] == "1.0.0"
    tv.lines.clear()
    assert doctor.doctor(tv.ctx) == 0
    assert f"warning: flimmer: {apps.FLIMMER_BRIDGE}" in tv.text


# Couchside: its signed repository, through a .flatpakref whose key is checked first.


def test_couchside_is_installed_from_its_signed_repository(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    assert install.install(tv.ctx, "couchside", True, None) == 0
    calls = changes(tv)
    assert calls[0].startswith("flatpak remote-add --user --if-not-exists flathub ")
    assert calls[1].startswith("flatpak install --user -y --noninteractive --from ")
    found = flatpak_state(tv.env)
    assert found["user"][COUCHSIDE] == {"version": "0.10.0", "origin": "couchside"}
    assert found["remotes"]["couchside"] == {"url": f"{release_server.url}/couchside/repo/", "gpg": True}
    tv.lines.clear()
    assert install.install(tv.ctx, "couchside", True, None) == 0
    assert "couchside 0.10.0 is already installed; left as it is (it updates itself" in tv.text
    tv.lines.clear()
    assert manage.update(tv.ctx, "couchside") == 0
    assert "couchside: it updates itself (Settings > Updates)" in tv.text
    assert doctor.doctor(tv.ctx) == 0
    # Removed with its remote; its data in ~/.var/app stays.
    assert manage.uninstall(tv.ctx, "couchside") == 0
    assert "couchside: removed" in tv.text
    assert COUCHSIDE not in flatpak_state(tv.env)["user"]
    assert "couchside" not in flatpak_state(tv.env)["remotes"]


def refused(tmp_path, release_server, page: bytes) -> list[str]:
    tv = television(tmp_path, release_server)
    release_server.pages["/couchside/couchside.flatpakref"] = page
    assert install.install(tv.ctx, "couchside", True, None) == 1
    assert "couchside: refused, nothing was installed: " in tv.text
    assert not any(" install " in f" {c} " for c in flatpak_calls(tv.env))
    return tv.lines


def test_a_flatpakref_with_another_key_or_application_is_refused(tmp_path, release_server):
    lines = refused(
        tmp_path / "a", release_server, releases.flatpakref(release_server, key=b"someone else's key")
    )
    assert any("does not carry the signing key pinned in versions.toml" in line for line in lines)
    lines = refused(tmp_path / "b", release_server, releases.flatpakref(release_server, name="evil.App"))
    assert any(f"is not for {COUCHSIDE}" in line for line in lines)
    plain = releases.flatpakref(release_server).replace(b"Url=https://", b"Url=http://")
    lines = refused(tmp_path / "c", release_server, plain)
    assert any("does not name an https:// repository" in line for line in lines)
    broken = releases.flatpakref(release_server).replace(b"GPGKey=", b"GPGKey=!!")
    lines = refused(tmp_path / "d", release_server, broken)
    assert any("does not carry the signing key" in line for line in lines)


def test_only_the_flatpak_ref_group_is_trusted_and_only_once(tmp_path, release_server):
    # Flatpak reads the [Flatpak Ref] group, and the last of a repeated key (GLib's key files).
    pinned = releases.flatpakref(release_server)
    other = releases.flatpakref(release_server, key=b"someone else's key")
    decoy = pinned.replace(b"[Flatpak Ref]", b"[Decoy]") + b"\n" + other
    lines = refused(tmp_path / "a", release_server, decoy)
    assert any("does not carry the signing key pinned in versions.toml" in line for line in lines)
    repeated = pinned + other.splitlines(keepends=True)[-1]
    lines = refused(tmp_path / "b", release_server, repeated)
    assert any("names GPGKey more than once" in line for line in lines)
    elsewhere = pinned.replace(b"[Flatpak Ref]", b"[Decoy]")
    lines = refused(tmp_path / "c", release_server, elsewhere)
    assert any(f"is not for {COUCHSIDE}" in line for line in lines)


def test_couchside_that_cannot_be_reached_or_installed(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    release_server.pages.pop("/couchside/couchside.flatpakref")
    assert install.install(tv.ctx, "couchside", True, None) == 1
    assert "couchside: cannot download " in tv.text
    tv = television(tmp_path / "again", release_server)
    tv.ctx.system.environ["STUB_FLATPAK_FAIL"] = "remote-add"
    assert install.install(tv.ctx, "couchside", True, None) == 1
    assert "couchside: Flathub could not be added" in tv.text
    tv.ctx.system.environ["STUB_FLATPAK_FAIL"] = "install"
    assert install.install(tv.ctx, "couchside", True, None) == 1
    assert "couchside: flatpak install failed (exit status 1)" in tv.text


def test_couchside_installed_from_its_old_address_gets_the_fix(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    old = "https://shreyasajj.github.io/couchside/repo/"
    releases.set_flatpak(
        tv.env,
        {
            "user": {COUCHSIDE: {"version": "0.9.0", "origin": "couchside-origin"}},
            "system": {},
            "remotes": {"couchside-origin": {"url": old, "gpg": True}},
        },
    )
    assert doctor.doctor(tv.ctx) == 1
    wanted = f"{release_server.url}/couchside/repo/"
    assert f"problem: couchside: it updates from {old}, which is not its repository any more" in tv.text
    assert f"flatpak remote-modify --user --url={wanted} couchside-origin && flatpak update" in tv.text
    # Not installed from its .flatpakref: its remote is someone else's to remove.
    assert manage.uninstall(tv.ctx, "couchside") == 0
    assert "couchside-origin" in flatpak_state(tv.env)["remotes"]


# VacuumTube: Flathub's application for the whole system (root, printed) and the real installer
# of release v100.0.0 for this user.


def test_vacuumtube_without_flathubs_system_application_prints_the_root_steps(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    assert install.install(tv.ctx, "vacuumtube", True, None) == 0
    assert (
        "the Bigscreen Bridge build is made from Flathub's VacuumTube installed for the whole system"
        in tv.text
    )
    assert f"    sudo flatpak remote-add --system --if-not-exists flathub {flatpak.FLATHUB}" in tv.lines
    assert f"    sudo flatpak install --system -y flathub {VACUUMTUBE}" in tv.lines
    assert "vacuumtube: needs root steps" in tv.text
    assert flatpak_calls(tv.env) == [f"flatpak info --system {VACUUMTUBE}"]
    assert not any("sudo" in call for call in tv.calls())


def test_vacuumtube_runs_its_real_checked_installer_and_its_updater(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    releases.system_vacuumtube(tv.env)
    assert install.install(tv.ctx, "vacuumtube", True, None) == 0
    updater = tv.ctx.paths.bin / "vacuumtube-bridge-update"
    assert updater.read_bytes() == (releases.VACUUMTUBE / "vacuumtube-bridge-update").read_bytes()
    assert "vacuumtube-bridge-update.timer" in enabled(tv)
    assert "--user start --no-block vacuumtube-bridge-update.service" in tv.calls()
    assert "vacuumtube: building it now; see journalctl --user -u vacuumtube-bridge-update.service" in tv.text
    assert APP["vacuumtube"].installed(tv.ctx) == "not built yet"
    tv.lines.clear()
    assert doctor.doctor(tv.ctx) == 0
    assert "warning: vacuumtube: not built yet; build it now" in tv.text
    tv.lines.clear()
    assert install.install(tv.ctx, "vacuumtube", True, None) == 0
    assert "vacuumtube: its updater is already installed; left as it is" in tv.text
    assert manage.update(tv.ctx, "vacuumtube") == 0
    assert "vacuumtube: its own updater is running (vacuumtube-bridge-update.service)" in tv.text


def test_vacuumtube_refused_until_flathub_ships_the_version_its_release_is_for(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    releases.system_vacuumtube(tv.env, "2.1.1")
    install.install(tv.ctx, "vacuumtube", True, None)
    # What the updater writes when Flathub's VacuumTube is not the one release v100.0.0 is for.
    records = Path(tv.env["XDG_STATE_HOME"]) / "vacuumtube-bridge"
    records.mkdir(parents=True)
    (records / "refused").write_text("v100.0.0 c0ffee\n")
    tv.lines.clear()
    assert status.status(tv.ctx, False) == 0
    assert "vacuumtube not built yet (tested 100.0.0)" in tv.text
    assert "  Flathub's VacuumTube: 2.1.1; update timer on" in tv.lines
    assert "Bigscreen Bridge v100.0.0 is made for another VacuumTube version, so it is not built" in tv.text
    tv.lines.clear()
    assert doctor.doctor(tv.ctx) == 0
    assert "warning: vacuumtube: Bigscreen Bridge v100.0.0 is made for another VacuumTube version" in tv.text
    # Built, once Flathub has shipped it.
    (records / "refused").unlink()
    (records / "installed").write_text("v100.0.0 c0ffee b0ba\n")
    assert APP["vacuumtube"].installed(tv.ctx) == "100.0.0"
    report = status.collect(tv.ctx)
    row = next(row for row in report["apps"] if row["app"] == "vacuumtube")
    assert (row["flathub"], row["built"], row["refused"], row["timer"]) == ("2.1.1", "v100.0.0", None, "on")


def test_vacuumtube_with_updates_off_and_its_problems(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    releases.system_vacuumtube(tv.env)
    assert install.install(tv.ctx, "vacuumtube", False, None) == 0
    assert "vacuumtube-bridge-update.timer" not in enabled(tv)
    tv.lines.clear()
    doctor.doctor(tv.ctx)
    assert "warning: vacuumtube: its automatic updates are off; to turn them on" in tv.text
    (tv.ctx.paths.units / "vacuumtube-bridge-update.timer").unlink()
    releases.set_flatpak(tv.env, {**flatpak_state(tv.env), "system": {}})
    tv.lines.clear()
    assert doctor.doctor(tv.ctx) == 1
    assert "problem: vacuumtube: Flathub's VacuumTube is not installed for the whole system" in tv.text
    assert "problem: vacuumtube: its update timer is missing" in tv.text
    tv.ctx.system.environ["STUB_SYSTEMCTL_FAIL"] = "start"
    assert manage.update(tv.ctx, "vacuumtube") == 1
    assert "vacuumtube: vacuumtube-bridge-update.service could not be started" in tv.text


def test_vacuumtube_installer_that_fails_or_does_not_match(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    releases.system_vacuumtube(tv.env)
    files = release_server.releases["VacuumTube"]["v100.0.0"]
    files["vacuumtube-bridge-update"] = b"#!/bin/sh\necho tampered\n"
    assert install.install(tv.ctx, "vacuumtube", True, None) == 1
    assert (
        "vacuumtube: refused, nothing was run: vacuumtube-bridge-update of v100.0.0 does not match" in tv.text
    )
    assert not (tv.ctx.paths.bin / "vacuumtube-bridge-update").exists()
    del release_server.releases["VacuumTube"]["v100.0.0"]
    assert install.install(tv.ctx, "vacuumtube", True, None) == 1
    assert "vacuumtube: cannot download " in tv.text
    # The real installer stops without the tools it needs.
    tv = television(tmp_path / "again", release_server)
    releases.system_vacuumtube(tv.env)
    tv.ctx.system.environ["STUB_FLATPAK_FAIL"] = "info"
    assert APP["vacuumtube"].install(tv.ctx, True) == apps.NEEDS_ROOT
    tv.ctx.system.environ["STUB_FLATPAK_FAIL"] = ""
    tv.ctx.system.environ["STUB_SYSTEMCTL_FAIL"] = "enable"
    assert install.install(tv.ctx, "vacuumtube", True, None) == 1
    assert "vacuumtube: its installer failed (exit status " in tv.text


def test_vacuumtube_is_removed_with_its_own_installer(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    releases.system_vacuumtube(tv.env)
    install.install(tv.ctx, "vacuumtube", True, None)
    tv.lines.clear()
    assert manage.uninstall(tv.ctx, "vacuumtube") == 0
    assert "vacuumtube 100.0.0: running its install.sh --remove" in tv.text
    assert "vacuumtube: removed" in tv.text
    assert not (tv.ctx.paths.bin / "vacuumtube-bridge-update").exists()
    assert "--user disable --now vacuumtube-bridge-update.timer" in tv.calls()
    # Flathub's VacuumTube for the whole system is root's, and stays.
    assert VACUUMTUBE in flatpak_state(tv.env)["system"]


def test_vacuumtube_that_cannot_be_removed(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    releases.system_vacuumtube(tv.env)
    install.install(tv.ctx, "vacuumtube", True, None)
    del release_server.releases["VacuumTube"]["v100.0.0"]
    assert manage.uninstall(tv.ctx, "vacuumtube") == 1
    assert "vacuumtube: its uninstaller could not be run; it is the release's install.sh --remove" in tv.text
    tv.ctx.versions = versions.load(
        'schema = 1\norganization = "Plasma-Bigscreen-Suite"\n[repositories.a]\nversion = "1.0.0"\n'
    )
    assert APP["vacuumtube"].uninstall(tv.ctx) == 1
    assert APP["vacuumtube"].install(tv.ctx, True) == apps.UNAVAILABLE
    assert "vacuumtube: versions.toml pins no release of VacuumTube" in tv.text
    assert APP["vacuumtube"].plan(tv.ctx) == "vacuumtube: nothing pinned to install"
    assert APP["couchside"].install(tv.ctx, True) == apps.UNAVAILABLE
    assert APP["couchside"].plan(tv.ctx) == "couchside: nothing pinned to install from"
    found = doctor.Findings()
    APP["couchside"].diagnose(tv.ctx, found)
    assert found == []


def test_a_vacuumtube_installer_that_fails_on_removal(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    releases.system_vacuumtube(tv.env)
    install.install(tv.ctx, "vacuumtube", True, None)
    tv.ctx.system.environ["STUB_FLATPAK_FAIL"] = "remote-delete"
    tv.ctx.system.environ["PATH"] = "/nonexistent"
    assert manage.uninstall(tv.ctx, "vacuumtube") == 1
    assert "vacuumtube: its uninstaller failed (exit status 127)" in tv.text


# Everything at once, and what a plain uninstall removes.


def test_all_installs_the_core_set_and_every_application(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    releases.system_vacuumtube(tv.env)
    assert install.install(tv.ctx, None, True, None, None, True) == 0
    assert len(tv.installs()) == 5
    for line in (
        "stremio-tv: installed",
        "couchside: installed",
        "vacuumtube: installed",
        "flimmer: not available",
    ):
        assert line in tv.lines
    record = state.read(tv.ctx.paths.state / "install.json")
    assert record["apps"] == ["couchside", "stremio-tv", "vacuumtube"]
    tv.lines.clear()
    assert status.status(tv.ctx, False) == 0
    assert "stremio-tv 1.0.0 (tested 1.0.0)" in tv.text
    assert "couchside 0.10.0 (tested 0.10.0)" in tv.text
    assert manage.update(tv.ctx, None) == 0
    # A plain uninstall removes the applications the suite installed, then everything else.
    assert manage.uninstall(tv.ctx, None) == 0
    assert flatpak_state(tv.env)["user"] == {}
    assert not tv.ctx.paths.suite.exists()


def test_a_plain_uninstall_leaves_applications_the_suite_did_not_install(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "glance", True, None)
    releases.set_flatpak(
        tv.env,
        {**flatpak_state(tv.env), "user": {STREMIO: {"version": "0.8.1", "origin": "stremio-tv-origin"}}},
    )
    assert manage.uninstall(tv.ctx, None) == 0
    assert STREMIO in flatpak_state(tv.env)["user"]


def test_selected_uninstall_with_an_absent_application(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "stremio-tv", True, None)
    assert manage.uninstall(tv.ctx, "stremio-tv,couchside") == 0
    assert state.read(tv.ctx.paths.state / "install.json")["apps"] == []


def test_an_application_that_cannot_be_removed(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "stremio-tv,couchside", True, None)
    tv.ctx.system.environ["STUB_FLATPAK_FAIL"] = "uninstall"
    assert manage.uninstall(tv.ctx, None) == 1
    for app in ("couchside", "stremio-tv"):
        assert f"{app}: flatpak uninstall failed (exit status 1)" in tv.text
    assert state.read(tv.ctx.paths.state / "install.json")["apps"] == ["couchside", "stremio-tv"]
    del tv.ctx.system.environ["STUB_FLATPAK_FAIL"]
    assert manage.uninstall(tv.ctx, None) == 0
    assert flatpak_state(tv.env)["user"] == {}
    assert not tv.ctx.paths.suite.exists()


# Bigscreen Remote: what it needs from root is printed, and doctor says whether it was done.


def test_the_remote_waits_for_its_root_steps_and_runs_none(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    tv.ctx.system.environ["BIGSCREEN_REMOTE_GROUPS"] = "tv video"
    tv.ctx.system.environ["BIGSCREEN_REMOTE_UINPUT"] = str(tmp_path / "missing-uinput")
    assert install.install(tv.ctx, "remote", True, None) == 0
    assert tv.installs() == []
    assert "bigscreen-remote: not installed yet: it needs these steps as root first" in tv.text
    user = tv.ctx.system.output(["id", "-un"]).strip()
    assert f"    sudo usermod -aG input {user}    (then log out and in again)" in tv.lines
    assert f"    echo '{UINPUT_RULE}' | sudo tee /etc/udev/rules.d/70-bigscreen-remote.rules" in tv.lines
    assert (
        f"    sudo udevadm control --reload && sudo udevadm trigger {tmp_path / 'missing-uinput'}" in tv.lines
    )
    assert "bigscreen-remote: needs root steps" in tv.text


def test_the_remote_without_a_checked_release_names_its_own_install(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    tested = versions.packaged()
    unchecked = versions.Repository("bigscreen-remote", "0.5.0")
    tv.ctx.versions = versions.VersionSet(
        tested.organization, {**tested.repositories, "bigscreen-remote": unchecked}
    )
    assert install.install_component(tv.ctx, BY_KEY["remote"], True) == apps.UNAVAILABLE
    assert (
        "bigscreen-remote: not installed: the tested release 0.5.0 has no installer the suite can check"
        in tv.text
    )
    assert "https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote#install" in tv.text
    install.plan(tv.ctx, install.choose("remote"), True)
    assert "  bigscreen-remote 0.5.0: see below" in tv.lines


def test_doctor_says_what_the_remote_still_needs(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "remote", True, None)
    assert BY_KEY["remote"].installed(tv.ctx.paths) == "1.0.0"
    tv.ctx.system.environ["BIGSCREEN_REMOTE_GROUPS"] = "tv"
    # The same stand-ins and python3, and nothing else: no cec-client, whatever this machine has.
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    for tool in releases.STUBS.iterdir():
        if tool.name != "cec-client":
            (stubs / tool.name).symlink_to(tool)
    (stubs / "python3").symlink_to(sys.executable)
    tv.ctx.system.environ["PATH"] = str(stubs)
    tv.lines.clear()
    assert doctor.doctor(tv.ctx) == 1
    assert (
        "problem: bigscreen-remote: it cannot read the remote or pass keys on until these are run as root: "
        in tv.text
    )
    assert "sudo usermod -aG input" in tv.text
    assert "warning: bigscreen-remote: cec-client is not installed" in tv.text
    assert "bigscreen-remote: the bridge does not see it" not in tv.text


def test_the_remote_version_and_an_install_without_its_uninstaller(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    remote = BY_KEY["remote"]
    info = remote.data(tv.ctx.paths) / "venv/lib/python3.12/site-packages/bigscreen_remote-dev.dist-info"
    info.mkdir(parents=True)
    assert remote.installed(tv.ctx.paths) == "unknown"
    assert remote.last_update(tv.ctx.paths) == type(remote.last_update(tv.ctx.paths))()
    assert manage.uninstall(tv.ctx, "remote") == 0
    assert "bigscreen-remote has no uninstaller; to remove it" in tv.text


# What the bridge says about Home Assistant.


def test_status_shows_what_the_bridge_says_about_home_assistant(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "bridge", True, None)
    pairing = {"paired_clients": 1, "last_paired_name": "Home Assistant"}
    (Path(tv.env["STUB_SYSTEMD"]) / "bridge-status.json").write_text(
        json.dumps({"diagnostics": {"pairing": pairing}})
    )
    tv.lines.clear()
    assert status.status(tv.ctx, False) == 0
    assert "the bridge does not report its version" in tv.text
    assert "  the bridge has 1 paired client(s), last Home Assistant" in tv.lines
    report = status.collect(tv.ctx)["integration"]
    assert (report["version"], report["paired_clients"], report["last_paired"]) == (None, 1, "Home Assistant")
    (Path(tv.env["STUB_SYSTEMD"]) / "bridge-status.json").write_text(json.dumps({"diagnostics": {}}))
    assert status.collect(tv.ctx)["integration"]["paired_clients"] is None
    pairing = {"paired_clients": 0, "last_paired_name": None}
    (Path(tv.env["STUB_SYSTEMD"]) / "bridge-status.json").write_text(
        json.dumps({"diagnostics": {"pairing": pairing}})
    )
    tv.lines.clear()
    status.status(tv.ctx, False)
    assert "  the bridge has 0 paired client(s)" in tv.lines


# The flatpak helpers on what flatpak answers.


def test_flatpak_answers_are_read_carefully(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    assert flatpak.info(tv.ctx.system, "no.Such.App") is None
    assert flatpak.version(tv.ctx.system, "no.Such.App") is None
    assert flatpak.remotes(tv.ctx.system) == {}
    tv.ctx.system.environ["STUB_FLATPAK_FAIL"] = "remotes"
    assert flatpak.remotes(tv.ctx.system) == {}
