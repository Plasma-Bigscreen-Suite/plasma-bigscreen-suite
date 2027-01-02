"""The probe and the released installer on a real system, without a desktop session: run in a
container by .github/workflows/platform-legs.yml, never by a bare `pytest`.

run.py gives what matrix.json says of the system: PLATFORM_EXPECT is a JSON object {fact path: value}
and PLATFORM_FAMILY its family of package names; PROBE_REPORT is the file the probe's report is kept in.
"""

from __future__ import annotations

import json
import os
import platform
import resource
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from bigscreen_suite import instructions, probe, programs, requirements
from bigscreen_suite.components import COMPONENTS
from bigscreen_suite.context import Context
from tests.fixtures.releases import ORGANIZATION, ReleaseServer, installs, publish_components, television

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "src/bigscreen_suite/data"
SUITE = "plasma-bigscreen-suite"
EXPECT = json.loads(os.environ["PLATFORM_EXPECT"])
# family: the command that prints each of the names that exist (names follow).
CATALOGUES = {
    "rpm-fedora": ["dnf", "--quiet", "repoquery", "--queryformat", "%{name}\n"],
    "apk": ["apk", "search", "--exact", "--quiet"],
}


@pytest.fixture(scope="module")
def report() -> dict:
    """The report of the probe as a program under this system's own python3."""
    python = shutil.which("python3", path="/usr/bin:/bin")
    source = ROOT / "src/bigscreen_suite/probe.py"
    done = subprocess.run([python, "-I", str(source), "--json"], capture_output=True, text=True, check=True)
    kept = Path(os.environ["PROBE_REPORT"])
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_text(done.stdout)
    return json.loads(done.stdout)


def test_the_report_has_no_errors_and_says_what_the_image_is(report):
    assert report["context"]["errors"] == []
    assert {path: probe.value(report["facts"], path) for path in EXPECT} == EXPECT


def loader_misses_something(path: str) -> bool:
    done = subprocess.run(["ldd", path], capture_output=True, text=True)
    return "not found" in done.stdout + done.stderr


def test_this_systems_own_programs_fit_this_system():
    """No false alarm: nothing speaks against any program the system itself installed, unless its loader
    does too (Arch Linux ships programs whose library is an optional package)."""
    # One look at everything: the probe keeps each library it has read open, over a thousand here.
    most = resource.getrlimit(resource.RLIMIT_NOFILE)[1]
    resource.setrlimit(resource.RLIMIT_NOFILE, (min(most, 1 << 16), most))
    host = probe.Host(os.environ)
    programs = [p for p in sorted(Path("/usr/bin").iterdir()) if p.is_file() and os.access(p, os.R_OK)]
    elf = [p for p in programs if p.open("rb").read(4) == b"\x7fELF" and p.stat().st_mode & stat.S_IXUSR]
    assert len(elf) > 5
    wrong = {str(p): found for p in elf if (found := probe.incompatibilities(host, str(p)))}
    print(f"not to be started here: {wrong}")
    assert {path: found for path, found in wrong.items() if not loader_misses_something(path)} == {}


def test_the_real_releases_programs_are_judged_as_the_loader_does(tmp_path):
    """The archives of the tested set, downloaded and checked, and never run: what is said of each
    program from its file alone is what this system's own loader says when it lists its libraries."""
    ctx = Context.from_environment({"HOME": str(tmp_path), "PATH": os.environ["PATH"]})
    host, seen = ctx.host(), 0
    for component in (c for c in COMPONENTS if c.compiled):
        pin = ctx.versions.repositories[component.repo]
        folder = tmp_path / component.repo
        fit = programs.choose(ctx, component, pin, folder)
        print(f"{component.repo} {pin.version}: {fit.source}: {fit.why or 'fits'}")
        assert fit.source in (programs.PREBUILT, programs.BUILD)
        if EXPECT["libc.kind"] == "musl":
            assert set(fit.codes) == {"binary.libc-mismatch"}
            continue
        if platform.machine() != "x86_64":
            assert set(fit.codes) == {"binary.machine-mismatch"}
            continue
        for path in (p for p in (folder / "unpacked-0").rglob("*") if p.is_file() and not p.is_symlink()):
            if path.open("rb").read(4) != b"\x7fELF":
                continue
            seen += 1
            # The loader lists and exits before any of the program runs.
            asked = ["/lib64/ld-linux-x86-64.so.2", "--list", str(path)]
            done = subprocess.run(asked, capture_output=True, text=True)
            told = (done.stdout + done.stderr).splitlines()
            lacks = [line for line in told if "not found" in line or "error while loading" in line]
            said = probe.incompatibilities(host, str(path))
            print(f"  {path.name}: probe {said}, loader {lacks}")
            assert bool(said) == bool(lacks)
    assert seen or EXPECT["libc.kind"] == "musl" or platform.machine() != "x86_64"


def test_a_verdict_and_instructions_for_every_component(report):
    known = instructions.load((DATA / "capabilities.toml").read_text())
    guide = instructions.Guide(report["facts"], known)
    for name, declaration in requirements.load((DATA / "requirements.json").read_text()).items():
        verdict = requirements.evaluate(declaration, report["facts"])
        print(f"{name}: {verdict.state}")
        for unmet in [*verdict.unmet, *(u for lost in verdict.limited for u in lost.unmet)]:
            print(f"  {unmet.code}: {unmet.why}")
            lines = instructions.remedy(guide, unmet.remedy, name)
            assert lines and all(lines)
            print("".join(f"    {line}\n" for line in lines), end="")


def test_every_package_name_exists(report):
    known = instructions.load((DATA / "capabilities.toml").read_text())
    family = instructions.Guide(report["facts"], known).family
    assert family == os.environ["PLATFORM_FAMILY"]
    if family not in CATALOGUES:
        pytest.skip(f"this image cannot look up the names of {family}")
    entries = known["capabilities"].items()
    names = {name: e["packages"][family] for name, e in entries if family not in e.get("absent", ())}
    argv = [*CATALOGUES[family], *sorted(set(names.values()))]
    done = subprocess.run(argv, capture_output=True, text=True, check=True, timeout=600)
    there = set(done.stdout.split())
    missing = {capability: name for capability, name in names.items() if name not in there}
    if probe.value(report["facts"], "python.typing.no_type_check_decorator"):
        # Never asked for here: this system's own python3 is one (Fedora 44 has no python3.14 beside it).
        missing.pop("python-before-3.15", None)
    assert missing == {}


# The program each of these capabilities is wanted for.
PROGRAMS = {"cec-client": "cec-client", "kscreen-doctor": "kscreen-doctor", "wireplumber": "wpctl"}


def test_the_packages_named_bring_their_programs(report):
    known = instructions.load((DATA / "capabilities.toml").read_text())
    family = instructions.Guide(report["facts"], known).family
    ask = {
        "rpm-fedora": [*CATALOGUES["rpm-fedora"], "--whatprovides", "/usr/bin/{}"],
        "apk": [*CATALOGUES["apk"], "cmd:{}"],
    }.get(family)
    if ask is None:
        pytest.skip(f"this image cannot look up the programs of {family}")
    for capability, program in PROGRAMS.items():
        argv = [*ask[:-1], ask[-1].format(program)]
        done = subprocess.run(argv, capture_output=True, text=True, check=True, timeout=600)
        assert known["capabilities"][capability]["packages"][family] in done.stdout.split(), program


def _loads_dbus_next(python: str) -> bool:
    done = subprocess.run([python, "-W", "ignore", "-c", "import dbus_next.aio, dbus_next.service"])
    return done.returncode == 0


def test_dbus_next_is_judged_as_python_itself_does(report):
    """The library itself, in this environment of the system's python3."""
    said = probe.value(report["facts"], "python.typing.no_type_check_decorator")
    assert said is _loads_dbus_next(sys.executable)


@pytest.mark.skipif(not shutil.which("python3.14"), reason="no other Python was set up here")
def test_the_remedy_for_a_too_new_python(tmp_path):
    """The workaround doctor names: the other Python, linked as this user's python3. And why undoing
    it means installing again: an environment made through the link needs the link."""
    links = tmp_path / "bin"
    links.mkdir()
    (links / "python3").symlink_to(shutil.which("python3.14"))
    env = {**os.environ, "PATH": f"{links}:{os.environ['PATH']}"}
    subprocess.run(["python3", "-m", "venv", str(tmp_path / "venv")], env=env, check=True)
    python = str(tmp_path / "venv/bin/python")
    subprocess.run([python, "-m", "pip", "install", "--quiet", "dbus-next==0.2.3"], check=True)
    assert _loads_dbus_next(python)
    source = ROOT / "src/bigscreen_suite/probe.py"
    done = subprocess.run(["python3", str(source), "--json"], env=env, capture_output=True, check=True)
    found = json.loads(done.stdout)["facts"]
    assert probe.value(found, "python.typing.no_type_check_decorator") is True
    (links / "python3").unlink()
    assert not os.path.exists(python)


def test_the_private_builds_folder_is_the_one_cmake_would_use(report):
    ctx = Context.from_environment({"HOME": "/home/tv", "PATH": os.environ["PATH"]})
    assert ctx.facts()["libraries"]["install_libdir"]["value"] == EXPECT["libraries.install_libdir"]
    assert ctx.libdirs is None


def test_the_piped_installer_with_this_systems_own_tools(tmp_path):
    """get.sh under this system's sh and sha256sum, then the released program, probing for real."""
    server = ReleaseServer(tmp_path / "server")
    try:
        tested = tmp_path / "versions.toml"
        tested.write_text(publish_components(server))
        build = [sys.executable, str(ROOT / "packaging/build_release.py"), "--version", "1.0.0"]
        dist = tmp_path / "dist"
        subprocess.run([*build, "--out", str(dist), "--versions", str(tested)], check=True)
        files = ("bigscreen-suite-1.0.0.pyz", "get.sh", "bigscreen_probe.py")
        server.publish(SUITE, "v1.0.0", {name: (dist / name).read_bytes() for name in files})
        env = television(tmp_path / "tv", server)
        del env["BIGSCREEN_PROBE_FACTS"]
        line = f"curl -fsSL {server.url}/{ORGANIZATION}/{SUITE}/releases/latest/download/get.sh | sh"
        done = subprocess.run(["sh", "-c", line], env=env, capture_output=True, text=True, timeout=300)
        print(done.stdout, done.stderr)
        assert done.returncode == 0
        assert len(installs(env)) == 5
        command = f"{env['HOME']}/.local/bin/bigscreen-suite"
        doctor = subprocess.run([command, "doctor", "--json"], env=env, capture_output=True, text=True)
        found = json.loads(doctor.stdout)
        print(json.dumps({name: about["state"] for name, about in found["components"].items()}, indent=1))
        assert {f["code"] for f in found["findings"] if f["code"].startswith("binary.")} <= {
            "binary.no-overlay"
        }

        server.releases[SUITE]["v1.0.0"]["bigscreen-suite-1.0.0.pyz"] += b"x"
        refused = subprocess.run(["sh", "-c", line], env=env, capture_output=True, text=True, timeout=300)
        assert refused.returncode == 1
        assert "does not match SHA256SUMS; nothing was installed" in refused.stderr
    finally:
        server.close()
