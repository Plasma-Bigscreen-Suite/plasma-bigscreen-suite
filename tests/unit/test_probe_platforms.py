"""The probe on whole systems, each a small file tree (tests/fixtures/platforms.py), and what the
suite's own requirements make of the facts. No system is recognised by name: the last one has no
os-release and no package manager the suite knows, and everything runs there.

tests/fixtures/facts/neon.json is the healthy television the installer's tests run on; it is the
probe's own report on the neon tree and is recorded with RECORD_FACTS=1.
"""

import json
import os
from pathlib import Path

import pytest

from bigscreen_suite import instructions, probe, requirements, versions
from tests.fixtures import platforms

DATA = Path(requirements.__file__).parent / "data"
DECLARATIONS = requirements.load((DATA / "requirements.json").read_text())
KNOWN = instructions.load((DATA / "capabilities.toml").read_text())
FACTS = Path(__file__).resolve().parents[1] / "fixtures/facts/neon.json"
PINS = versions.load((DATA.parents[2] / "versions.toml").read_text()).repositories
ON_DBUS_NEXT = ["bigscreen-bridge", "bigscreen-remote", "plasma-assist"]  # some releases of each
APPS = ["stremio-tv", "couchside", "flimmer", "VacuumTube"]


@pytest.fixture(scope="module")
def reports() -> dict[str, dict]:
    return {name: platforms.look(name) for name in platforms.EVERY}


def verdicts(report: dict) -> dict[str, requirements.Verdict]:
    return {name: requirements.evaluate(d, report["facts"]) for name, d in DECLARATIONS.items()}


def values(report: dict, *paths: str) -> list:
    return [probe.value(report["facts"], path) for path in paths]


@pytest.mark.parametrize("name", platforms.ALL)
def test_nothing_goes_wrong_and_bigscreen_is_found(reports, name):
    report = reports[name]
    assert report["schema"] == 1
    assert report["context"]["errors"] == []
    assert values(report, "kde.bigscreen.installed", "cpu.machine", "qt.version") == [
        True,
        "x86_64",
        "6.12.0",
    ]
    assert values(report, "dbus.reachable") == [True]
    for path, fact in probe.flat(report["facts"]):
        assert set(fact) == {"value", "source", "confidence", "alternatives", "note"}, path
        assert (fact["value"] is None) == (fact["confidence"] == "unknown"), path


@pytest.mark.parametrize("name", ["neon", "nixos", "custom_prefix", "unknown"])
def test_everything_is_usable(reports, name):
    assert {v.state for v in verdicts(reports[name]).values()} == {"ok"}
    assert all(not v.assumed for v in verdicts(reports[name]).values())


def test_the_unknown_system_really_is_unknown(reports):
    report = reports["unknown"]
    names = [f"packaging.os_release.{key}" for key in ("id", "id_like", "version_id", "pretty_name")]
    assert values(report, *names) == [None] * 4
    assert values(report, "packaging.managers", "packaging.primary") == [[], "source"]


def test_neon_resolves_to_the_folders_it_always_had(reports):
    libs = "/usr/lib/x86_64-linux-gnu"
    assert values(
        reports["neon"],
        "libraries.install_libdir",
        "qt.qml_import_dirs",
        "qt.runtime_version",
        "session.state",
        "libc.version",
        "cpu.x86_64_level",
        "cec.usable",
        "packaging.primary",
        "packaging.deb_names",
    ) == [
        "lib/x86_64-linux-gnu",
        [f"{libs}/qt6/qml"],
        "6.12.0",
        "bigscreen-running",
        "2.39",
        "x86-64-v3",
        True,
        "apt",
        "deb",
    ]
    assert values(reports["neon"], "libraries.search_path")[0][0] == libs


def test_fedora_has_lib64_other_tool_names_and_no_running_session(reports):
    report = reports["fedora"]
    assert values(
        report,
        "libraries.install_libdir",
        "libraries.search_path",
        "qt.qml_import_dirs",
        "qt.qtpaths",
        "qt.tools.qml",
        "dbus.tools.qdbus",
        "qt.private_api_tag",
        "session.state",
        "security.selinux",
        "security.selinux_exec",
        "packaging.primary",
    ) == [
        "lib64",
        ["/usr/lib64", "/usr/lib"],
        ["/usr/lib64/qt6/qml"],
        "/usr/bin/qtpaths-qt6",
        True,
        True,
        "Qt_6.12_PRIVATE_API",
        "bigscreen-installed",
        "enforcing",
        True,
        "dnf",
    ]
    found = verdicts(report)
    assert [lost.feature for lost in found["bigscreen-remote"].limited] == ["cec"]
    # Python 3.15 is new enough for everything and lacks what dbus-next needs of it.
    assert {name for name, v in found.items() if v.state == "blocked"} == set(ON_DBUS_NEXT)
    for name in ON_DBUS_NEXT:
        assert [unmet.code for unmet in found[name].unmet] == ["python.no-dbus-next"]
    # The missing cec-client is the remote's alone.
    assert {v.state for name, v in found.items() if name not in ON_DBUS_NEXT} == {"ok"}


@pytest.mark.parametrize("name", platforms.ALL)
def test_what_dbus_next_needs_is_looked_for_and_not_told_from_the_version(reports, name):
    assert values(reports[name], "python.typing.no_type_check_decorator") == [name != "fedora"]


def test_fedora_on_aarch64_is_what_was_measured_there(reports):
    report = reports["fedora_arm"]
    assert report["context"]["errors"] == []
    assert values(
        report,
        *("cpu.machine", "libc.loader", "libc.version", "libraries.install_libdir", "qt.runtime_version"),
        *("qt.tools.qml", "qt.tools.qdbus", "qt.modules.org_kde_bigscreen_ui.present", "kde.kf6.version"),
        *("session.state", "media.tools.wpctl", "media.tools.pw_record", "flatpak.arch", "python.headers"),
        *("python.modules.evdev", "python.typing.no_type_check_decorator", "security.selinux"),
        *("packaging.primary", "build.cxx", "build.system_headers"),
    ) == [
        *("aarch64", "/lib/ld-linux-aarch64.so.1", "2.44", "lib64", "6.12.1"),
        *(False, True, False, "6.33.0"),
        *("bigscreen-running", True, False, "aarch64", False),
        *(False, False, "enforcing"),
        *("dnf", False, False),
    ]
    found = verdicts(report)
    codes = {name: [unmet.code for unmet in v.unmet] for name, v in found.items() if v.unmet}
    assert codes == {
        "bigscreen-bridge": ["python.no-dbus-next"],
        "bigscreen-remote": ["python.no-dbus-next", "python.no-evdev"],
        "plasma-glance": ["binary.no-program"],
        "plasma-ambient": ["binary.no-program"],
        "plasma-assist": ["python.no-dbus-next", "media.no-pipewire-tools"],
        "couchside": ["app.no-bundle"],
    }
    # Bridge 0.16.1 ran there (it uses dbus-fast, below); only its screen wanted the qml program.
    assert [lost.feature for lost in found["bigscreen-bridge"].limited] == ["status-screen"]


@pytest.mark.parametrize(
    ("name", "last", "first", "later"),
    [  # Measured: those of `last` do not start there, the others do. Bridge 0.16.0 pins dbus-next.
        ("plasma-assist", "0.10.0", "0.10.1", "0.10.2"),
        ("bigscreen-bridge", "0.16.0", "0.16.1", "0.16.2"),
        ("bigscreen-remote", "0.11.4", "0.11.5", "0.11.6"),
    ],
)
def test_a_requirement_ends_with_the_release_that_lifts_it(reports, name, last, first, later):
    facts, needs = reports["fedora_arm"]["facts"], DECLARATIONS[name]

    def codes(version: str | None) -> list[str]:
        return [unmet.code for unmet in requirements.evaluate(needs, facts, False, version).unmet]

    assert "python.no-dbus-next" in codes(last)
    for version in (first, later, "1.0.0"):
        assert "python.no-dbus-next" not in codes(version)


def test_no_pinned_release_is_blocked_by_what_it_no_longer_needs(reports):
    """Fails when versions.toml has reached a requirement's `fixed_in` and it still blocks."""
    for name, declaration in DECLARATIONS.items():
        pin = PINS.get(name)
        lifted = {
            item["id"]
            for item in requirements.every({name: declaration})
            if pin and "fixed_in" in item and not versions.newer(item["fixed_in"], pin.version)
        }
        for system, report in reports.items():
            found = requirements.evaluate(declaration, report["facts"], False, pin and pin.version)
            lost = [unmet.id for each in found.limited for unmet in each.unmet]
            assert lifted.isdisjoint([*(unmet.id for unmet in found.unmet), *lost]), (name, system)


def test_musl_with_systemd_loses_two_features_and_nothing_else(reports):
    report = reports["alpine"]
    assert values(report, "libc.kind", "libc.version", "libraries.install_libdir") == ["musl", "1.2.6", "lib"]
    assert values(report, "python.wheel_platforms")[0][0] == "musllinux_1_2_x86_64"
    found = verdicts(report)
    assert [lost.feature for lost in found["plasma-assist"].limited] == ["wake-word", "captions"]
    assert {v.state for name, v in found.items() if name != "plasma-assist"} == {"ok"}


def test_without_systemd_the_services_are_blocked_and_the_applications_are_not(reports):
    report = reports["void"]
    assert values(report, "init.system", "init.user_manager", "init.timers") == ["runit", "runit", "none"]
    found = verdicts(report)
    for name in ("bigscreen-bridge", "bigscreen-remote", "plasma-glance", "plasma-ambient", "plasma-assist"):
        assert found[name].state == "blocked"
        assert "service.no-user-manager" in [unmet.code for unmet in found[name].unmet]
    # Neither a program for this C library nor the tools to build one.
    assert "binary.no-program" in [unmet.code for unmet in found["plasma-glance"].unmet]
    assert [found[name].state for name in APPS] == ["ok", "ok", "ok", "blocked"]
    # The suite's own nightly run needs no systemd.
    assert found["bigscreen-suite"].state == "ok"


def test_nixos_store_paths(reports):
    report = reports["nixos"]
    kind, primary, store, runtime = values(
        report,
        "packaging.system_kind",
        "packaging.primary",
        "python.store_path",
        "qt.runtime_version",
    )
    assert (kind, primary, store, runtime) == ("nixos", "nix", True, "6.12.0")
    assert values(report, "libraries.search_path")[0][0].startswith("/nix/store/")
    assert values(report, "libc.loader")[0].startswith("/nix/store/")


def test_a_custom_prefix_comes_before_the_system(reports):
    report = reports["custom_prefix"]
    assert values(report, "libraries.search_path", "qt.qml_import_dirs") == [
        ["/opt/kde/lib64", "/usr/lib"],
        ["/opt/kde/lib64/qml", "/usr/lib/qt6/qml"],
    ]
    version = probe.lookup(report["facts"], "kde.bigscreen.version")
    assert (version["value"], version["confidence"], version["note"]) == (
        "6.8.80",
        "derived",
        "from 6.8.80git",
    )
    assert values(report, "packaging.primary", "packaging.managers") == ["source", ["pacman"]]


def test_the_recorded_television_is_what_the_probe_says_today(reports):
    facts = json.loads(json.dumps(reports["neon"]["facts"]))
    if os.environ.get("RECORD_FACTS"):
        FACTS.write_text(json.dumps({"schema": 1, "facts": facts}, indent=1) + "\n")
    assert json.loads(FACTS.read_text())["facts"] == facts
