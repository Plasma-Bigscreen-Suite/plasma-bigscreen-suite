"""The installer on systems that lack something: what is said, what is left out, what goes on
(docs/contracts.md, sections 16 and 17)."""

import ast
import json
import shutil
from pathlib import Path

import pytest

from bigscreen_suite import advice, bigscreen_ui, cli, doctor, install, manage, probe, versions
from bigscreen_suite.components import BY_KEY
from bigscreen_suite.findings import Findings
from bigscreen_suite.requirements import Lost, Unmet, Verdict
from bigscreen_suite.system import System
from tests.component.suite_support import television
from tests.fixtures import platforms, releases
from tests.fixtures.bigscreen_ui import LIBRARY, module
from tests.fixtures.bigscreen_ui import system as fake_system

SOURCE = Path(doctor.__file__).parent
SCREENS = "bigscreen-bridge,bigscreen-remote"


def refusing(tv) -> None:
    tv.ctx.system.environ["BIGSCREEN_SUITE_ENFORCE"] = "1"


def findings(tv) -> list[dict]:
    tv.lines.clear()
    doctor.doctor(tv.ctx, as_json=True)
    return json.loads(tv.text)["findings"]


# Installing.


def test_advice_changes_nothing_that_is_done(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    tv.runs_on("void")
    assert install.install(tv.ctx, None, True, None) == 0
    assert len(tv.installs()) == 5
    assert (
        "warning: plasma-glance: it may not run here: it runs as a systemd user service, and no systemd "
        "user manager answers." in tv.text
    )
    assert "warning: plasma-glance: it may not run here: its released program is for x86_64 with" in tv.text
    assert "    sudo xbps-install -S cmake gcc qt6-base-devel" in tv.text
    assert "limitation: plasma-assist: the wake word: not available here" in tv.text


def test_enforced_the_default_set_leaves_out_what_cannot_run(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    tv.runs_on("void")
    refusing(tv)
    assert install.install(tv.ctx, None, True, None, None, True) == 0
    assert tv.installs() == []
    for repo in releases.ENTRY:
        assert f"{repo}: not supported here" in tv.text
        assert f"{repo}: not usable; nothing was downloaded or changed" in tv.text
    # The applications that only need Flatpak are installed all the same.
    assert "stremio-tv: installed" in tv.lines
    assert "couchside: installed" in tv.lines
    assert "vacuumtube: not supported here" in tv.lines


def test_enforced_what_was_asked_for_by_name_fails_with_the_remedy(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    facts = platforms.look("neon")["facts"]
    facts["qt"]["runtime_version"] = probe.fact("6.4.2")
    tv.has(facts)
    refusing(tv)
    before = len(release_server.requests)
    assert install.install(tv.ctx, "glance", True, None) == 1
    assert len(release_server.requests) == before, "nothing was downloaded"
    assert tv.installs() == []
    assert "problem: plasma-glance: it cannot run here: it needs Qt 6.8 or newer." in tv.text
    assert "    update the system: sudo apt update && sudo apt full-upgrade" in tv.text
    assert "plasma-glance: failed" in tv.lines
    # The others are not affected by it, and neither is the same request without enforcement.
    assert install.install(tv.ctx, "bridge,assist", True, None) == 0
    tv.ctx.system.environ["BIGSCREEN_SUITE_ENFORCE"] = "0"
    assert install.install(tv.ctx, "glance", True, None) == 0


def test_enforced_an_application_named_with_apps_fails(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    facts = platforms.look("neon")["facts"]
    facts["flatpak"]["installed"] = probe.fact(False)
    tv.has(facts)
    refusing(tv)
    assert install.install(tv.ctx, "bridge", True, None, "stremio-tv") == 1
    assert "problem: stremio-tv: it cannot run here: it is a Flatpak application" in tv.text
    assert "bigscreen-bridge: installed" in tv.lines
    assert install.install(tv.ctx, "bridge", True, None, None, True) == 0


def test_what_nobody_can_tell_is_said_so(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    tv.has({})
    refusing(tv)
    assert install.install(tv.ctx, "glance", True, None) == 1
    assert "plasma-glance: whether it can run here is not known: it needs Qt 6.8" in tv.text
    assert "plasma-glance: cannot tell; nothing was downloaded" in tv.text


def test_enforced_updates(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, None, True, None, "stremio-tv,couchside")
    tv.runs_on("void")
    refusing(tv)
    tv.lines.clear()
    assert manage.update(tv.ctx, None) == 0
    assert "plasma-glance: not usable; nothing was downloaded or changed" in tv.text
    assert "stremio-tv: at the tested release or newer" in tv.text
    assert manage.update(tv.ctx, "glance") == 1
    facts = platforms.look("neon")["facts"]
    facts["flatpak"]["installed"] = probe.fact(False)
    tv.has(facts)
    assert manage.update(tv.ctx, "couchside") == 1
    assert manage.update(tv.ctx, None) == 0


@pytest.mark.parametrize("said", ["", "0", "false", "no", "off", "OFF", "2", "enforce"])
def test_what_does_not_turn_enforcement_on(tmp_path, release_server, said):
    tv = television(tmp_path, release_server)
    assert not tv.ctx.enforce
    tv.ctx.system.environ["BIGSCREEN_SUITE_ENFORCE"] = said
    assert not tv.ctx.enforce


@pytest.mark.parametrize("said", ["1", "true", "yes", "on", " On "])
def test_what_turns_enforcement_on(tmp_path, release_server, said):
    tv = television(tmp_path, release_server)
    tv.ctx.system.environ["BIGSCREEN_SUITE_ENFORCE"] = said
    assert tv.ctx.enforce


# A fault in the advice itself.


def _data(tmp_path, **files) -> Path:
    """The suite's data folder with other contents in some files."""
    folder = tmp_path / "data"
    shutil.copytree(SOURCE / "data", folder)
    for name, text in files.items():
        (
            folder / {"requirements": "requirements.json", "capabilities": "capabilities.toml"}[name]
        ).write_text(text)
    return folder


def _unnamed() -> str:
    """Declarations that ask for a capability nobody named, and forget one altogether."""
    raw = json.loads((SOURCE / "data/requirements.json").read_text())
    for declaration in raw["declarations"]:
        for item in declaration["requires"]:
            if item["remedy"]["kind"] in ("package", "build"):
                item["remedy"]["capabilities"] = ["something-new"]
            elif item["remedy"]["kind"] == "text":
                del item["remedy"]["text"]
    return json.dumps(raw)


FAULTY = {
    "garbled requirements": {"requirements": "{"},
    "requirements of a later form": {"requirements": '{"schema": 9}'},
    "garbled capabilities": {"capabilities": "[[["},
    "remedies that cannot be worded": {"requirements": _unnamed()},
    "both": {"requirements": "[]", "capabilities": "schema = 1"},
}


@pytest.mark.parametrize("enforced", [False, True])
@pytest.mark.parametrize("files", FAULTY.values(), ids=FAULTY)
def test_a_fault_in_the_advice_stops_nothing(tmp_path, release_server, files, enforced):
    tv = television(tmp_path, release_server)
    tv.ctx.data = _data(tmp_path, **files)
    # Something is missing for everything, so everything has to be worded.
    tv.has({**platforms.look("neon")["facts"], "init": {"user_manager": probe.fact("none")}})
    tv.ctx.system.environ["BIGSCREEN_SUITE_SERVICE_BACKEND"] = "systemd-user"
    wrong = "requirements" in files and "something-new" not in files["requirements"]
    if enforced and wrong:
        refusing(tv)
    tv.ctx.system.environ["BIGSCREEN_REMOTE_GROUPS"] = "tv input"
    assert install.install(tv.ctx, None, True, None, "stremio-tv") == 0
    assert len(tv.installs()) == 5
    assert manage.update(tv.ctx, None) == 0
    assert doctor.doctor(tv.ctx) in (0, 1)
    said = [line for line in tv.text.splitlines() if "this is a fault in the suite" in line]
    assert len(said) == len(set(said)) >= 1, "each fault once"
    assert said[0].startswith("warning: bigscreen-suite: ")
    assert manage.uninstall(tv.ctx, None) == 0


def test_doctor_says_what_it_could_not_tell(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "glance", True, None)
    tv.ctx.data = _data(tmp_path, requirements="{")
    (finding,) = [f for f in findings(tv) if f["code"] == "suite.advice-failed"]
    assert (finding["level"], finding["component"]) == ("warning", "bigscreen-suite")
    assert {about["state"] for about in json.loads(tv.text)["components"].values()} == {"unknown"}


def test_the_steps_for_root_are_named_without_any_facts(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    tv.ctx.system.environ.update(
        BIGSCREEN_REMOTE_GROUPS="tv", BIGSCREEN_PROBE_FACTS=str(tmp_path / "none.json")
    )
    assert install.install(tv.ctx, "remote", True, None) == 0
    assert "sudo usermod -aG input" in tv.text
    assert "it needs these steps as root first" in tv.text


@pytest.mark.parametrize("files", FAULTY.values(), ids=FAULTY)
def test_the_health_check_refuses_a_release_with_such_data(tmp_path, files):
    advice.check(SOURCE / "data")
    with pytest.raises(Exception):  # noqa: B017 - any of them ends `health`
        advice.check(_data(tmp_path, **files))


# Doctor.


def test_one_component_that_cannot_run_leaves_the_others_as_they_are(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, None, True, None, "stremio-tv")
    facts = platforms.look("neon")["facts"]
    facts["kde"]["layershellqt"]["present"] = probe.fact(False)
    tv.has(facts)
    of_glance = [f for f in findings(tv) if f["code"] == "kde.layershellqt-missing"]
    assert [(f["component"], f["level"], f["feature"]) for f in of_glance] == [
        ("plasma-glance", "warning", None),
        ("plasma-assist", "limitation", "visuals"),
    ]
    assert of_glance[0]["remedy"] == {
        "kind": "package",
        "lines": ["sudo apt install liblayershellqtinterface6"],
        "needs_root": True,
        "restart": False,
    }
    assert of_glance[0]["found"] == "kde.layershellqt.present=false"
    states = {name: about["state"] for name, about in json.loads(tv.text)["components"].items()}
    assert states.pop("plasma-glance") == "blocked"
    assert states.pop("plasma-assist") == "limited"
    assert set(states.values()) == {"ok"}


ON_DBUS_NEXT = ("bigscreen-bridge", "bigscreen-remote", "plasma-assist")
OLD = "0.10.0"  # of every component here, older than any without dbus-next


def _dbus_next(tv) -> list[dict]:
    return [f for f in findings(tv) if f["code"] == "python.no-dbus-next"]


def _brings(tv, key: str, **changes) -> Path:
    """The declaration an installed release leaves in its data folder: it needs no dbus-next."""
    repo = BY_KEY[key].repo
    ours = tv.ctx.declarations()[repo]
    kept = [item for item in ours["requires"] if item["code"] != "python.no-dbus-next"]
    path = BY_KEY[key].data(tv.ctx.paths) / "requirements.json"
    path.write_text(json.dumps({**ours, "requires": kept, **changes}))
    return path


def test_a_python_dbus_next_cannot_be_loaded_by(tmp_path, release_server):
    tv = television(tmp_path, release_server, OLD)
    install.install(tv.ctx, None, True, None)
    assert _dbus_next(tv) == []
    tv.runs_on("fedora_arm")
    bridge, remote, assist = found = _dbus_next(tv)
    assert tuple(f["component"] for f in found) == ON_DBUS_NEXT
    for finding in found:
        assert finding["level"] == "warning"
        assert "dbus-next 0.2.3" in finding["message"] and "Python 3.15" in finding["message"]
        assert finding["found"] == "python.typing.no_type_check_decorator=false"
    # Each has a release without it. Remote's and Assist's own updaters do not start, so those are got
    # with their install lines.
    (line,) = remote["remedy"]["lines"]
    assert line.startswith("release 0.11.5 and newer need no dbus-next; install the newest one")
    assert line.endswith("/bigscreen-remote/releases/latest/download/get.sh | sh")
    (line,) = assist["remedy"]["lines"]
    assert "0.10.1" in line
    assert line.endswith("/plasma-assist/releases/latest/download/get.sh | sh")
    states = {name: about["state"] for name, about in json.loads(tv.text)["components"].items()}
    assert [states[name] for name in ON_DBUS_NEXT] == ["blocked"] * 3
    # So has the bridge, for one that was installed by itself long ago.
    (line,) = bridge["remedy"]["lines"]
    assert "0.16.1" in line
    assert line.endswith("/bigscreen-bridge/releases/latest/download/install.sh | sh")


def test_a_newer_release_ends_the_finding_whether_pinned_or_installed(tmp_path, release_server):
    tv = television(tmp_path, release_server, OLD)
    tv.runs_on("fedora")

    def assist() -> str:
        findings(tv)
        return json.loads(tv.text)["components"]["plasma-assist"]["state"]

    assert assist() == "blocked", "not installed: the tested release would be"
    tv.ctx.versions = versions.load(releases.publish_components(release_server, "0.10.2"))
    assert assist() == "ok"
    tv.ctx.versions = versions.load(releases.publish_components(release_server, OLD))
    refusing(tv)
    assert install.install(tv.ctx, "assist", True, None) == 1
    assert "plasma-assist: it cannot run here: its library dbus-next" in tv.text
    del tv.ctx.system.environ["BIGSCREEN_SUITE_ENFORCE"]
    install.install(tv.ctx, "assist", True, None)
    # Installed and too old is judged as it is, also when the tested one is past it. Installing the
    # tested one over it is the way out, so that is not refused.
    tv.ctx.versions = versions.load(releases.publish_components(release_server, "0.10.2"))
    assert assist() == "blocked"
    refusing(tv)
    assert install.install(tv.ctx, "assist", True, None) == 0
    assert BY_KEY["assist"].installed(tv.ctx.paths) == "0.10.2"
    assert assist() == "ok"


def test_the_bridge_is_installed_and_updated_on_python_3_15(tmp_path, release_server):
    tv = television(tmp_path, release_server, "0.16.1")
    tv.runs_on("fedora_arm")
    refusing(tv)
    assert install.install(tv.ctx, "bridge", True, None) == 0
    assert "it cannot run here" not in tv.text
    assert manage.update(tv.ctx, "bridge") == 0


@pytest.mark.parametrize(
    ("pinned", "state", "said"), [("0.11.2", "blocked", True), ("0.11.5", "limited", False)]
)
def test_remote_on_python_3_15_before_and_after_its_pin_moves(tmp_path, release_server, pinned, state, said):
    tv = television(tmp_path, release_server, pinned)
    tv.runs_on("fedora_arm")
    tv.ctx.system.environ["FAKE_HALF"] = "bigscreen-remote" if said else ""
    assert install.install(tv.ctx, "remote", True, None) == (1 if said else 0)
    assert ("release 0.11.5 and newer need no dbus-next" in tv.text) is said
    assert "wait for a release" not in tv.text
    tv.lines.clear()
    doctor.doctor(tv.ctx, as_json=True)
    about = json.loads(tv.text)["components"]["bigscreen-remote"]
    assert (about["installed"], about["state"]) == (pinned, state)
    if said:  # the next tested release goes over what the failed one left
        tv.ctx.versions = versions.load(releases.publish_components(release_server, "0.11.5"))
        tv.ctx.system.environ["FAKE_HALF"] = ""
        tv.lines.clear()
        assert install.install(tv.ctx, "remote", True, None) == 0
        assert "dbus-next" not in tv.text
        assert BY_KEY["remote"].installed(tv.ctx.paths) == "0.11.5"


def test_an_installed_release_lifts_a_requirement_itself(tmp_path, release_server):
    tv = television(tmp_path, release_server, OLD)
    install.install(tv.ctx, None, True, None)
    tv.runs_on("fedora")
    _brings(tv, "assist")
    assert [f["component"] for f in _dbus_next(tv)] == ["bigscreen-bridge", "bigscreen-remote"]
    assert json.loads(tv.text)["components"]["plasma-assist"]["state"] == "ok"
    refusing(tv)
    assert manage.update(tv.ctx, "assist") == 0
    assert manage.update(tv.ctx, "remote") == 1


def test_an_installed_release_older_than_the_tested_one_is_judged_by_the_suites(tmp_path, release_server):
    tv = television(tmp_path, release_server, "0.9.0")
    install.install(tv.ctx, None, True, None)
    _brings(tv, "assist")
    tv.ctx.versions = versions.load(releases.publish_components(release_server, OLD))
    tv.runs_on("fedora")
    assert "plasma-assist" in [f["component"] for f in _dbus_next(tv)]


def _unworded(raw: dict) -> dict:
    return {**raw, "requires": [{**raw["requires"][0], "remedy": {"kind": "package"}}]}


@pytest.mark.parametrize(
    ("change", "said"),
    [
        (lambda raw: {**raw, "schema": 9}, "schema must be 1"),
        (lambda raw: {**raw, "component": "plasma-glance"}, "is about plasma-glance"),
        (lambda raw: [raw], "not a declaration"),
        (_unworded, "remedy.capabilities is missing"),
    ],
)
def test_a_declaration_that_cannot_be_read_leaves_the_suites(tmp_path, release_server, change, said):
    tv = television(tmp_path, release_server, OLD)
    install.install(tv.ctx, None, True, None)
    tv.runs_on("fedora")
    path = _brings(tv, "assist")
    path.write_text(json.dumps(change(json.loads(path.read_text()))))
    assert tuple(f["component"] for f in _dbus_next(tv)) == ON_DBUS_NEXT
    (fault,) = [f for f in json.loads(tv.text)["findings"] if f["code"] == "suite.advice-failed"]
    assert str(path) in fault["message"] and said in fault["message"]


def test_a_declaration_that_asks_nothing(tmp_path, release_server):
    tv = television(tmp_path, release_server, OLD)
    install.install(tv.ctx, "assist", True, None)
    tv.runs_on("fedora")
    path = BY_KEY["assist"].data(tv.ctx.paths) / "requirements.json"
    path.write_text('{"schema": 1, "component": "plasma-assist"}')
    assert _dbus_next(tv) == []
    assert "suite.advice-failed" not in tv.text


def test_advice_leaves_the_exit_status_and_enforcement_sets_it(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "ambient", True, None)
    assert doctor.doctor(tv.ctx) == 0
    tv.runs_on("void")
    assert doctor.doctor(tv.ctx) == 0
    assert "warning: plasma-ambient: it may not run here" in tv.text
    refusing(tv)
    assert doctor.doctor(tv.ctx) == 1
    assert "problem: plasma-ambient: it cannot run here" in tv.text


def test_an_installed_program_made_for_another_system(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "glance", True, None)
    programs = BY_KEY["glance"].data(tv.ctx.paths) / "current/bin"
    programs.mkdir(parents=True)
    # The system the program is compared with, read from its files.
    root = tmp_path / "other"
    platforms.neon(root)
    tv.ctx.system.environ["BIGSCREEN_PROBE_ROOT"] = str(root)
    inside = Path(str(root) + str(programs))
    inside.mkdir(parents=True)
    (inside / "plasma-glance").write_bytes(platforms.elf(interpreter=platforms.MUSL))
    (inside / "plasma-glance-service").write_text("#!/bin/sh\n")
    (finding,) = [f for f in findings(tv) if f["code"].startswith("binary.")]
    assert finding["code"] == "binary.libc-mismatch"
    assert finding["message"].startswith(
        "plasma-glance cannot run here: it is for musl and this system has glibc; run its installer again"
    )
    # Nothing to compare with is no finding.
    (root / "usr/bin/python3.12").write_text("")
    assert [f for f in findings(tv) if f["code"].startswith("binary.")] == []


def test_verbose_begins_with_the_platform(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    facts = platforms.look("neon")["facts"]
    facts["kde"]["plasma"]["version"] = probe.fact("6.8.4", "a", "ambiguous", ["6.7: b"], "two copies")
    del facts["session"]
    tv.has(facts)
    assert doctor.doctor(tv.ctx, verbose=True) == 0
    assert tv.lines[0] == "Platform:"
    assert "  session.state: unknown  (this probe reports no session.state)" in tv.lines
    assert "  qt.runtime_version: 6.12.0" in tv.lines
    assert "  kde.plasma.version: 6.8.4  (ambiguous; not 6.7: b; two copies)" in tv.lines
    assert tv.lines[-1] == "No problems found."


def test_json_says_what_every_component_can_do(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    tv.runs_on("alpine")
    tv.ctx.system.environ["BIGSCREEN_REMOTE_GROUPS"] = "tv"
    assert doctor.doctor(tv.ctx, as_json=True) == 0
    report = json.loads(tv.text)
    assert (report["schema"], report["enforced"], report["findings"]) == (1, False, [])
    assert report["components"]["plasma-assist"] == {
        "installed": None,
        "state": "limited",
        "unmet": [],
        "limited": ["wake-word", "captions"],
        "root_steps": [],
        "assumed": [],
        "plan": {"binary": "build", "service": "systemd-user", "updates": "systemd-timer"},
    }
    assert report["platform"]["libc.kind"]["value"] == "musl"


def test_the_remote_is_told_in_this_systems_words(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "remote", True, None)
    tv.runs_on("alpine")
    tv.ctx.system.environ["BIGSCREEN_REMOTE_GROUPS"] = "tv"
    (finding,) = [f for f in findings(tv) if f["code"] == "input.uinput-denied"]
    assert finding["remedy"]["lines"][0].startswith("doas adduser ")
    assert finding["remedy"]["needs_root"] is True


def test_every_finding_has_a_code_of_the_agreed_form():
    codes = set()
    for name in ("doctor.py", "apps.py", "bigscreen_ui.py"):
        for node in ast.walk(ast.parse((SOURCE / name).read_text())):
            if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "add" and len(node.args) > 1:
                (code,) = [k.value.value for k in node.keywords if k.arg == "code"]
                codes.add(code)
    documented = (SOURCE.parents[1] / "docs/contracts.md").read_text()
    for declaration in json.loads((SOURCE / "data/requirements.json").read_text())["declarations"]:
        for item in declaration["requires"] + [r for f in declaration["features"] for r in f["requires"]]:
            codes.add(item["code"])
    assert {code for code in codes if f"`{code}`" not in documented} == set()


# KDE Bigscreen UI in other library folders.


@pytest.mark.parametrize(
    ("name", "libdir", "options"),
    [
        ("fedora", "lib64", " -DKDE_INSTALL_LIBDIR=lib64 -DKDE_INSTALL_QMLDIR=lib64/qml"),
        ("alpine", "lib", " -DKDE_INSTALL_LIBDIR=lib -DKDE_INSTALL_QMLDIR=lib/qml"),
        ("neon", "lib/x86_64-linux-gnu", ""),
    ],
)
def test_a_private_build_in_this_systems_library_folder(tmp_path, release_server, name, libdir, options):
    tv = television(tmp_path, release_server)
    tv.ctx.versions = versions.load(releases.publish_components(release_server) + LIBRARY)
    tv.ctx.system.environ["FAKE_SCREEN_IMPORTS"] = SCREENS
    libs, qml = fake_system(tmp_path)
    tv.ctx.libdirs = (str(libs),)
    tv.ctx.system.environ["STUB_QT_QML"] = str(qml)
    install.install(tv.ctx, "bridge", True, None)
    tv.runs_on(name)
    expected = tv.ctx.paths.data / "bigscreen-suite/bigscreen-ui" / libdir / "qml"
    (finding,) = [f for f in findings(tv) if f["component"] == "bigscreen-ui"]
    assert finding["code"] == "bigscreen-ui.missing"
    assert f"looked in {expected} and {qml}" in finding["message"]
    pin = tv.ctx.versions.libraries["bigscreen-ui"]
    text = "\n".join(bigscreen_ui.build_commands(tv.ctx, tv.ctx.host(), pin, system=True, private=True))
    assert f"-DCMAKE_SKIP_INSTALL_RPATH=ON{options}\n" in text
    assert f'> "{expected}/org/kde/bigscreen/ui/BUILD-INFO"' in text
    # A build there is found, whatever the facts say the folder should be.
    module(expected)
    tv.runs_on("neon")
    assert [f for f in findings(tv) if f["component"] == "bigscreen-ui"] == []


@pytest.mark.parametrize(
    ("name", "command"),
    [("fedora_arm", "sudo dnf install bigscreen-ui"), ("alpine", "doas apk add bigscreen-ui")],
)
def test_a_system_that_packages_the_library_is_told_its_package(tmp_path, release_server, name, command):
    tv = television(tmp_path, release_server)
    tv.ctx.versions = versions.load(releases.publish_components(release_server) + LIBRARY)
    tv.ctx.system.environ["FAKE_SCREEN_IMPORTS"] = SCREENS
    libs, qml = fake_system(tmp_path)
    tv.ctx.libdirs = (str(libs),)
    tv.ctx.system.environ["STUB_QT_QML"] = str(qml)
    install.install(tv.ctx, "bridge", True, None)
    tv.runs_on(name)
    (finding,) = [f for f in findings(tv) if f["component"] == "bigscreen-ui"]
    assert finding["code"] == "bigscreen-ui.missing"
    assert (finding["remedy"]["kind"], finding["remedy"]["lines"]) == ("package", [command])
    assert "git clone" not in finding["message"]
    assert "docs/install.md#kde-bigscreen-ui" in finding["message"], "for a release without the package"


def test_fedora_is_told_the_package_that_has_the_qml_program(tmp_path, release_server):
    """Measured: qt6-qtdeclarative was installed and there was no qml-qt6; its -devel brought it."""
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "bridge,remote", True, None)
    tv.runs_on("fedora_arm")
    told = [f["remedy"]["lines"] for f in findings(tv) if f["code"] == "qt.no-qml-runner"]
    assert told == [["sudo dnf install qt6-qtdeclarative-devel"]] * 2


# Applications and processors.


@pytest.mark.parametrize("everything", [False, True])
def test_couchside_without_a_build_for_this_processor(tmp_path, release_server, everything):
    """Measured on aarch64: `ok`, then Flatpak's `No such ref`, and its remote left behind."""
    tv = television(tmp_path, release_server)
    tv.ctx.machine = "aarch64"
    tv.runs_on("fedora_arm")
    before = len(flatpak_changes(tv))
    assert install.install(tv.ctx, "couchside", True, None, None, everything) == 1
    assert "couchside: failed" in tv.lines
    assert "its releases are for x86_64 only" in tv.text
    assert "couchside: not installed: there is no build of it for aarch64" in tv.text
    changed = flatpak_changes(tv)[before:]
    assert not any("--from" in call for call in changed)
    if everything:
        assert "stremio-tv: installed" in tv.lines
    else:
        assert changed == [], "nothing was asked of Flatpak"
    assert "couchside" not in releases.flatpak_state(tv.env)["remotes"]
    doctor.doctor(tv.ctx, as_json=True)
    about = json.loads(tv.lines[-1])["components"]["couchside"]
    assert (about["state"], about["unmet"]) == ("blocked", ["app.no-bundle"])


def test_enforced_couchside_is_only_left_out_of_all(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    tv.ctx.machine = "aarch64"
    tv.runs_on("fedora_arm")
    refusing(tv)
    assert install.install(tv.ctx, "bridge", True, None, None, True) == 0
    assert "couchside: not supported here" in tv.lines


def test_a_couchside_that_is_there_already_is_left_as_it_is(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    install.install(tv.ctx, "couchside", True, None)
    tv.runs_on("fedora_arm")
    assert install.install(tv.ctx, "couchside", True, None) == 0
    assert "couchside: kept" in tv.lines


def flatpak_changes(tv) -> list[str]:
    calls = releases.flatpak_calls(tv.env)
    return [call for call in calls if not call.startswith(("flatpak info ", "flatpak remotes "))]


def test_a_copy_in_another_import_folder_counts(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    _, qml = fake_system(tmp_path)
    tv.ctx.system.environ.update(STUB_QT_QML=str(qml), QML_IMPORT_PATH=str(tmp_path / "opt/qml"))
    folder = module(tmp_path / "opt/qml")
    found = bigscreen_ui.find(tv.ctx, qml)
    assert (found.folder, found.where) == (folder, "a QML import folder")


def test_a_read_only_usr_is_never_built_into(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    facts = platforms.look("fedora")["facts"]
    facts["packaging"]["system_kind"] = probe.fact("ostree")
    facts["packaging"]["primary"] = probe.fact("rpm-ostree")
    tv.has(facts)
    pin = versions.load(releases.publish_components(release_server) + LIBRARY).libraries["bigscreen-ui"]
    tv.ctx.system.environ.update(PATH="", BIGSCREEN_PROBE_ROOT=str(tmp_path))  # no qtpaths anywhere
    lines = bigscreen_ui.build_commands(tv.ctx, tv.ctx.host(), pin, system=True, private=False)
    assert lines[0].startswith("rpm-ostree install cmake gcc-c++ git")
    assert "for this user only, without root:" in lines
    assert not any("/usr" in line for line in lines)
    assert "$(qtpaths6 --query QT_VERSION)" in lines[-1]


def test_qtpaths_is_named_as_this_system_calls_it(tmp_path):
    tree = platforms.Tree(tmp_path)
    environ = platforms.fedora(tmp_path)
    assert bigscreen_ui._qtpaths(platforms.Asked(environ)) == "qtpaths-qt6"
    tree.remove("/usr/bin/qtpaths-qt6")
    platforms.qtpaths(tree, "/usr/lib64/qt6/bin/qtpaths6", "/usr/lib64/qt6/qml", "/usr/lib64")
    assert bigscreen_ui._qtpaths(platforms.Asked(environ)) == "/usr/lib64/qt6/bin/qtpaths6"


# The bridge's status through whatever D-Bus client there is.

STATUS = '{"snapshot": {}, "note": "it\'s"}'


@pytest.mark.parametrize(
    ("client", "arguments", "answer"),
    [
        (
            "gdbus",
            "call --session --dest org.bigscreen.Bridge --object-path /org/bigscreen/Bridge "
            "--method org.bigscreen.Bridge.Status.Status",
            '("{\\"snapshot\\": {}, \\"note\\": \\"it\'s\\"}",)',
        ),
        (
            "dbus-send",
            "--session --print-reply=literal --dest=org.bigscreen.Bridge /org/bigscreen/Bridge "
            "org.bigscreen.Bridge.Status.Status",
            "   " + STATUS,
        ),
        (
            "qdbus-qt6",
            "org.bigscreen.Bridge /org/bigscreen/Bridge org.bigscreen.Bridge.Status.Status",
            STATUS,
        ),
    ],
)
def test_the_bridges_status_without_busctl(tmp_path, client, arguments, answer):
    tree = platforms.Tree(tmp_path)
    tree.tool(f"/{client}", {arguments: answer})
    assert System({"PATH": str(tmp_path)}).bridge_status() == json.loads(STATUS)
    tree.tool(f"/{client}", {arguments: "gibberish ("})
    assert System({"PATH": str(tmp_path)}).bridge_status() is None


def test_a_component_that_declares_nothing_is_usable(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    assert advice.verdict(tv.ctx, "something-new").state == "ok"


def test_what_doctors_own_checks_of_the_remote_say_is_not_said_twice(tmp_path, release_server):
    lost = Lost("cec", "a CEC remote", "Phones go on.", (Unmet("cec", "cec.no-client", "no client", "", ""),))
    found = Findings()
    advice.explain(
        television(tmp_path, release_server).ctx,
        "remote",
        Verdict("remote", "limited", limited=(lost,)),
        found,
    )
    assert list(found) == []


# The command line.


def test_probe_and_doctor_options(tmp_path, capsys):
    env = releases.television(tmp_path)
    assert cli.run(["probe", "--json", "--only", "cpu"], env) == 0
    assert list(json.loads(capsys.readouterr().out)["facts"]) == ["cpu"]
    assert cli.run(["probe"], env) == 0
    assert "qt.runtime_version: 6.12.0" in capsys.readouterr().out
    assert cli.run(["probe", "--only", "nothing"], env) == 2
    assert "unknown section 'nothing'" in capsys.readouterr().err
    assert cli.run(["doctor", "--json"], env) == 0
    assert json.loads(capsys.readouterr().out)["schema"] == 1
    assert cli.run(["doctor", "--verbose"], env) == 0
    assert capsys.readouterr().out.startswith("Platform:\n")
    env["BIGSCREEN_PROBE_FACTS"] = str(tmp_path / "none.json")
    assert cli.run(["doctor", "--json"], env) == 2
    assert "none.json" in capsys.readouterr().err
