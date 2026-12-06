"""Check out and build the real components at the releases of `versions.toml` (the tested set).

Each repository is cloned from the organization into the work folder (`BIGSCREEN_CROSS_WORK`,
default `.cross/` in this checkout), checked out at its ref, and built the way its own CI builds
it, without coverage. A build is kept and reused while the commit stays the same. Nothing is
installed: every program runs from the work folder.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ORGANIZATION = "https://github.com/Plasma-Bigscreen-Suite"
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
VERSIONS_FILE = ROOT / "versions.toml"
OVERRIDE = re.compile(r"(?P<name>[A-Za-z0-9-]{1,64})=(?P<ref>[A-Za-z0-9._/-]{1,200})")


class BuildFailed(RuntimeError):
    """A repository could not be checked out or built; the message has the command's last lines."""


def refs(environ: dict[str, str] | None = None) -> dict[str, str]:
    """The ref of each repository this folder builds: its release tag in versions.toml, then
    `BIGSCREEN_CROSS_REFS` ("name=ref ..."). A name of versions.toml that is not built here (the
    Home Assistant integration) is accepted in the override and ignored."""
    with VERSIONS_FILE.open("rb") as handle:
        tested = tomllib.load(handle)["repositories"]
    chosen = {name: f"v{table['version']}" for name, table in tested.items() if _builds(name)}
    for word in (environ if environ is not None else os.environ).get("BIGSCREEN_CROSS_REFS", "").split():
        match = OVERRIDE.fullmatch(word)
        if match is None or match["name"] not in tested or match["ref"].startswith("-"):
            raise ValueError(f"BIGSCREEN_CROSS_REFS: {word!r} is not <repository>=<ref> of versions.toml")
        if match["name"] in chosen:
            chosen[match["name"]] = match["ref"]
    return chosen


def _builds(name: str) -> bool:
    return hasattr(Builds, "_" + name.replace("-", "_"))


def branch_builds(environ: dict[str, str] | None = None) -> bool:
    """Whether any ref is a branch rather than a release tag."""
    return any(not re.fullmatch(r"v\d+\.\d+\.\d+", ref) for ref in refs(environ).values())


@dataclass
class Built:
    name: str
    ref: str
    commit: str
    source: Path
    paths: dict[str, Path] = field(default_factory=dict)


def _run(argv: list[str], cwd: Path | None = None, env: dict[str, str] | None = None) -> str:
    result = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        tail = "\n".join((result.stdout + result.stderr).splitlines()[-30:])
        raise BuildFailed(f"{' '.join(argv)} exited with {result.returncode}:\n{tail}")
    return result.stdout


class Builds:
    def __init__(self, work: Path | None = None, jobs: int | None = None) -> None:
        self.work = Path(work or os.environ.get("BIGSCREEN_CROSS_WORK") or ROOT / ".cross").resolve()
        self.jobs = jobs or os.cpu_count() or 2
        self.refs = refs()
        self._built: dict[str, Built] = {}

    def checkout(self, name: str) -> tuple[Path, str]:
        source = self.work / "src" / name
        ref = self.refs[name]
        if not (source / ".git").is_dir():
            source.parent.mkdir(parents=True, exist_ok=True)
            _run(["git", "clone", "--quiet", "--filter=blob:none", f"{ORGANIZATION}/{name}.git", str(source)])
        _run(["git", "fetch", "--quiet", "origin", ref], cwd=source)
        _run(["git", "checkout", "--quiet", "--force", "--detach", "FETCH_HEAD"], cwd=source)
        _run(["git", "clean", "--quiet", "-fdx", "-e", "build-cross"], cwd=source)
        return source, _run(["git", "rev-parse", "HEAD"], cwd=source).strip()

    def get(self, name: str) -> Built:
        if name not in self._built:
            source, commit = self.checkout(name)
            built = Built(name, self.refs[name], commit, source)
            stamp = self.work / f"{name}.built"
            fresh = stamp.is_file() and stamp.read_text() == commit
            getattr(self, "_" + name.replace("-", "_"))(built, fresh)
            stamp.write_text(commit)
            self._built[name] = built
        return self._built[name]

    def _venv(self, name: str, fresh: bool, *requirements: str) -> Path:
        venv = self.work / "venv" / name
        if not fresh:
            shutil.rmtree(venv, ignore_errors=True)
            _run([sys.executable, "-m", "venv", str(venv)])
            _run([str(venv / "bin" / "pip"), "install", "--quiet", "--no-cache-dir", *requirements])
        return venv

    def _cmake(self, built: Built, fresh: bool, target: str, *options: str) -> Path:
        build = built.source / "build-cross"
        if not fresh:
            _run(["cmake", "-S", str(built.source), "-B", str(build), "-DCMAKE_BUILD_TYPE=Release", *options])
        _run(["cmake", "--build", str(build), "--target", target, f"-j{self.jobs}"])
        return build

    # One method per repository: what its own CI builds, without coverage.

    def _bigscreen_bridge(self, built: Built, fresh: bool) -> None:
        venv = self._venv("bigscreen-bridge", fresh, str(built.source))
        built.paths["program"] = venv / "bin" / "bigscreen-bridge"
        built.paths["monitor"] = built.source / "bigscreen-bridge" / "kwin" / "monitor.js"

    def _plasma_glance(self, built: Built, fresh: bool) -> None:
        build = self._cmake(built, fresh, "plasma-glance-service")
        built.paths["program"] = build / "bin" / "plasma-glance-service"

    def _plasma_ambient(self, built: Built, fresh: bool) -> None:
        # The test hooks give the service an idle source the tests drive (a FIFO) instead of the
        # compositor's idle notifications; release builds have it off.
        build = self._cmake(built, fresh, "plasma-ambient-service", "-DAMBIENT_TEST_HOOKS=ON")
        built.paths["program"] = build / "src" / "service" / "plasma-ambient-service"
        built.paths["endpoints"] = built.source / "tests" / "fixtures" / "endpoints-offline.json"

    def _plasma_assist(self, built: Built, fresh: bool) -> None:
        venv = self._venv("plasma-assist", fresh, str(built.source))
        built.paths["python"] = venv / "bin" / "python"

    def _bigscreen_remote(self, built: Built, fresh: bool) -> None:
        # The remote's action runner and state cache only: no evdev, no uinput, no CEC.
        venv = self._venv("bigscreen-remote", fresh, "--no-deps", str(built.source), "dbus-next==0.2.3")
        built.paths["python"] = venv / "bin" / "python"


def main(argv: list[str]) -> int:
    """`python3 tests/cross/support/builds.py checkout NAME...`: only the checkouts, for CI, which
    installs each component's build dependencies with the component's own ci/setup.sh first."""
    if len(argv) < 2 or argv[0] != "checkout":
        print("usage: builds.py checkout NAME...", file=sys.stderr)
        return 2
    builds = Builds()
    for name in argv[1:]:
        source, commit = builds.checkout(name)
        print(f"{name} {builds.refs[name]} {commit} {source}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
