"""Check out and build the real components at the releases of `versions.toml` (the tested set).

Each repository is cloned from the organization into the work folder (`BIGSCREEN_CROSS_WORK`,
default `.cross/` in this checkout), checked out at its ref, and built the way its own CI builds
it, without coverage. A build is kept and reused while the commit stays the same. Nothing is
installed: every program runs from the work folder. The build tools must be there already
(setup-fedora.sh in CI): a component's own CI setup scripts are never run.

`BIGSCREEN_CROSS_COMMITS` ("name=commit ...", from packaging/compatibility.py) fixes the commit of
each ref, so every set of a run tests the same sources.

`BIGSCREEN_CROSS_STORE` names a folder of built programs (class Store) that jobs with the same
container can share, so one revision is compiled once. Anything that does not match exactly is
built. Without it nothing is stored. The Python components are installed every time.

    python -m tests.cross.support.builds key             print all a bundle's use depends on, but its commit
    python -m tests.cross.support.builds import FOLDER   take the intact bundles found in FOLDER
    python -m tests.cross.support.builds prune           drop all but BIGSCREEN_CROSS_PLAN_COMMITS
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ORGANIZATION = "https://github.com/Plasma-Bigscreen-Suite"
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
VERSIONS_FILE = ROOT / "versions.toml"
OVERRIDE = re.compile(r"(?P<name>[A-Za-z0-9-]{1,64})=(?P<ref>[A-Za-z0-9._/-]{1,200})")
COMMIT = re.compile(r"[0-9a-f]{40}")
# The installed packages a build's result depends on: the toolchain, Qt, KDE Frameworks, and every
# header and static library.
TOOLCHAIN = re.compile(
    r"(gcc|cpp|binutils|cmake|make|ninja-build|glibc|libgcc|libstdc\+\+|qt6-|kf6-|layer-shell-qt|python3\.12)"
    r"|\S+-(devel|headers|static) "
)
VARIABLES = ("CC", "CXX", "CFLAGS", "CXXFLAGS", "CPPFLAGS", "LDFLAGS", "CMAKE_GENERATOR", "CMAKE_PREFIX_PATH")
MANIFEST = "manifest.json"
SCHEMA = 1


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


def commits(text: str, variable: str) -> list[tuple[str, str]]:
    """The (repository, commit) pairs of "name=commit ..."; a repository may be there twice."""
    pairs = []
    for word in text.split():
        name, _, commit = word.partition("=")
        if not _builds(name) or not COMMIT.fullmatch(commit):
            raise ValueError(f"{variable}: {word!r} is not <repository>=<full commit>")
        pairs.append((name, commit))
    return pairs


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


def environment(work: Path) -> dict | None:
    """What a compiled program depends on besides its sources and the recipe, or None where the
    installed packages cannot be listed (then nothing is stored or reused)."""
    if shutil.which("rpm") is None:
        return None
    listed = _run(["rpm", "-qa", "--qf", "%{NAME} %{EPOCHNUM}:%{VERSION}-%{RELEASE}.%{ARCH}\n"])
    return {
        "machine": platform.machine(),
        "libc": " ".join(platform.libc_ver()),
        "image": os.environ.get("BIGSCREEN_CROSS_IMAGE", ""),
        "work": str(work),  # the build folder's path is compiled in
        "variables": {name: os.environ.get(name, "") for name in VARIABLES},
        "packages": sorted(line for line in listed.splitlines() if TOOLCHAIN.match(line)),
    }


def recipe() -> str:
    """How things are built: this file and the container's setup script."""
    digest = hashlib.sha256()
    for path in (Path(__file__), HERE / "setup-fedora.sh"):
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def dbus_library(source: Path) -> str:
    """The D-Bus library a checkout of the remote declares: dbus-next up to 0.11.4, dbus-fast since."""
    with (source / "pyproject.toml").open("rb") as handle:
        declared = tomllib.load(handle)["project"]["dependencies"]
    found = [requirement for requirement in declared if requirement.startswith("dbus-")]
    if len(found) != 1:
        raise BuildFailed(f"{source} declares no single D-Bus library: {declared}")
    return found[0]


class Rejected(ValueError):
    """A bundle that is damaged, or is not what its name says."""


class Store:
    """Built programs, one tar per component, commit, environment and recipe. Its manifest names
    all four in full and the SHA-256 of each file; a bundle is used only when everything matches."""

    def __init__(self, folder: Path, environment: dict, recipe: str) -> None:
        self.folder = Path(folder)
        self.environment = environment
        self.recipe = recipe

    @classmethod
    def configured(cls, work: Path) -> Store | None:
        folder = os.environ.get("BIGSCREEN_CROSS_STORE")
        found = environment(work) if folder else None
        return cls(ROOT / folder, found, recipe()) if found else None

    def path(self, component: str, commit: str) -> Path:
        return self.folder / self._name(component, commit, self.environment, self.recipe)

    @staticmethod
    def _name(component: str, commit: str, environment: dict, recipe: str) -> str:
        keys = (json.dumps(environment, sort_keys=True), recipe)
        short = "-".join(hashlib.sha256(key.encode()).hexdigest()[:12] for key in keys)
        return f"{component}-{commit}-{short}.tar"

    @classmethod
    def read(cls, bundle: Path) -> tuple[dict, dict[str, bytes]]:
        """The manifest and the files of a bundle, checked against each other and its name."""
        try:
            with tarfile.open(bundle, "r:") as tar:
                members = tar.getmembers()
                if not all(member.isreg() for member in members):
                    raise Rejected("it holds something that is not a file")
                files = {member.name: tar.extractfile(member).read() for member in members}
            manifest = json.loads(files.pop(MANIFEST))
            name = cls._name(*(manifest[key] for key in ("component", "commit", "environment", "recipe")))
            if manifest["schema"] != SCHEMA or name != bundle.name:
                raise Rejected("its manifest is of another build")
            if len(members) != len(files) + 1 or manifest["files"].keys() != files.keys() or not files:
                raise Rejected("its files are not those of its manifest")
            folder = f"src/{manifest['component']}/build-cross/"
            for path, data in files.items():
                if not path.startswith(folder) or ".." in path.split("/"):
                    raise Rejected(f"{path} is outside the build folder")
                if hashlib.sha256(data).hexdigest() != manifest["files"][path]:
                    raise Rejected(f"{path} does not have its recorded SHA-256")
        except Rejected:
            raise
        except (tarfile.TarError, OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            raise Rejected(f"it cannot be read ({error!r})") from error
        return manifest, files

    def load(self, component: str, commit: str, work: Path, program: Path) -> str:
        """Puts the stored program in the work folder; "" when done, else why it has to be built."""
        bundle = self.path(component, commit)
        if not bundle.is_file():
            return "no bundle for this key"
        try:
            manifest, files = self.read(bundle)
            if manifest["environment"] != self.environment or manifest["recipe"] != self.recipe:
                raise Rejected("its manifest is of another build")
            if program.relative_to(work).as_posix() not in files:
                raise Rejected("the program is not in it")
        except Rejected as error:
            bundle.unlink()
            return f"bundle rejected: {error}"
        for path, data in files.items():
            target = work / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            target.chmod(0o755)
        return ""

    def save(self, component: str, ref: str, commit: str, work: Path, program: Path) -> None:
        path = program.relative_to(work).as_posix()
        data = program.read_bytes()
        manifest = {
            "schema": SCHEMA,
            "component": component,
            "ref": ref,
            "commit": commit,
            "environment": self.environment,
            "recipe": self.recipe,
            "files": {path: hashlib.sha256(data).hexdigest()},
            "run": os.environ.get("GITHUB_RUN_ID", ""),
        }
        bundle = self.path(component, commit)
        self.folder.mkdir(parents=True, exist_ok=True)
        partial = bundle.with_suffix(".partial")
        with tarfile.open(partial, "w") as tar:
            for name, content in {MANIFEST: json.dumps(manifest, indent=1).encode(), path: data}.items():
                info = tarfile.TarInfo(name)
                info.size = len(content)
                tar.addfile(info, io.BytesIO(content))
        partial.replace(bundle)

    def take(self, source: Path) -> int:
        """Copies the intact bundles found under `source`; the number taken."""
        taken = 0
        for bundle in sorted(source.rglob("*.tar")):
            try:
                self.read(bundle)
            except Rejected as error:
                print(f"cross: not imported, {bundle.name}: {error}")
                continue
            self.folder.mkdir(parents=True, exist_ok=True)
            partial = self.folder / (bundle.name + ".partial")
            shutil.copyfile(bundle, partial)
            partial.replace(self.folder / bundle.name)
            taken += 1
        return taken

    def prune(self, planned: list[tuple[str, str]]) -> int:
        """Drops every bundle but those of `planned` for this environment; the number dropped."""
        keep = {self.path(component, commit) for component, commit in planned}
        old = [bundle for bundle in self.folder.glob("*.tar") if bundle not in keep]
        for bundle in old:
            bundle.unlink()
        return len(old)


def line(record: dict) -> str:
    text = (
        f"cross: {record['action']} {record['component']} {record['ref']} at {record['commit']}"
        f" in {record['seconds']:.1f} s (checkout {record['checkout_seconds']:.1f} s)"
    )
    return f"{text}: {record['reason']}" if record["reason"] else text


class Builds:
    def __init__(self, work: Path | None = None, jobs: int | None = None, store: Store | None = None) -> None:
        self.work = Path(work or os.environ.get("BIGSCREEN_CROSS_WORK") or ROOT / ".cross").resolve()
        self.jobs = jobs or os.cpu_count() or 2
        self.refs = refs()
        text = os.environ.get("BIGSCREEN_CROSS_COMMITS", "")
        self.commits = dict(commits(text, "BIGSCREEN_CROSS_COMMITS"))
        self.store = store or Store.configured(self.work)
        # One entry per component: whether it was built or reused, why, and the seconds it took.
        self.records: list[dict] = []
        self._built: dict[str, Built] = {}

    def checkout(self, name: str) -> tuple[Path, str]:
        source = self.work / "src" / name
        ref = self.refs[name]
        if self.commits:
            if name not in self.commits:
                raise ValueError(f"BIGSCREEN_CROSS_COMMITS has no commit for {name}")
            ref = self.commits[name]
        if not (source / ".git").is_dir():
            source.parent.mkdir(parents=True, exist_ok=True)
            _run(["git", "clone", "--quiet", "--filter=blob:none", f"{ORGANIZATION}/{name}.git", str(source)])
        _run(["git", "fetch", "--quiet", "origin", ref], cwd=source)
        _run(["git", "checkout", "--quiet", "--force", "--detach", "FETCH_HEAD"], cwd=source)
        _run(["git", "clean", "--quiet", "-fdx", "-e", "build-cross"], cwd=source)
        commit = _run(["git", "rev-parse", "HEAD"], cwd=source).strip()
        if commit != self.commits.get(name, commit):
            raise BuildFailed(f"{name} is at {commit}, not at the planned commit {self.commits[name]}")
        return source, commit

    def get(self, name: str) -> Built:
        if name not in self._built:
            started = time.monotonic()
            source, commit = self.checkout(name)
            checked_out = time.monotonic()
            built = Built(name, self.refs[name], commit, source)
            stamp = self.work / f"{name}.built"
            # The stamp knows the commit only, not the environment: a store's key is stricter.
            fresh = self.store is None and stamp.is_file() and stamp.read_text() == commit
            record = {"component": name, "ref": built.ref, "commit": commit, "action": "built", "reason": ""}
            self.records.append(record)
            getattr(self, "_" + name.replace("-", "_"))(built, fresh)
            stamp.write_text(commit)
            record["checkout_seconds"] = round(checked_out - started, 1)
            record["seconds"] = round(time.monotonic() - checked_out, 1)
            (self.work / "cross-builds.json").write_text(json.dumps(self.records, indent=1))
            self._built[name] = built
        return self._built[name]

    def _venv(self, name: str, fresh: bool, *requirements: str) -> Path:
        venv = self.work / "venv" / name
        if not fresh:
            shutil.rmtree(venv, ignore_errors=True)
            _run([sys.executable, "-m", "venv", str(venv)])
            _run([str(venv / "bin" / "pip"), "install", "--quiet", "--no-cache-dir", *requirements])
        return venv

    def _cmake(self, built: Built, fresh: bool, program: str, *options: str) -> Path:
        """Builds the target `program` is named after, or takes it from the store. It is the only
        file kept: these programs link only the container's libraries, and hold their QML."""
        build = built.source / "build-cross"
        result = build / program
        if self.store is not None:
            shutil.rmtree(build, ignore_errors=True)
            reason = self.store.load(built.name, built.commit, self.work, result)
            self.records[-1].update(action="built" if reason else "reused", reason=reason)
            if not reason:
                return result
        if not fresh or not (build / "CMakeCache.txt").is_file():
            _run(["cmake", "-S", str(built.source), "-B", str(build), "-DCMAKE_BUILD_TYPE=Release", *options])
        _run(["cmake", "--build", str(build), "--target", result.name, f"-j{self.jobs}"])
        if self.store is not None:
            self.store.save(built.name, built.ref, built.commit, self.work, result)
        return result

    # One method per repository: what its own CI builds, without coverage.

    def _bigscreen_bridge(self, built: Built, fresh: bool) -> None:
        venv = self._venv("bigscreen-bridge", fresh, str(built.source))
        built.paths["program"] = venv / "bin" / "bigscreen-bridge"
        built.paths["monitor"] = built.source / "bigscreen-bridge" / "kwin" / "monitor.js"

    def _plasma_glance(self, built: Built, fresh: bool) -> None:
        built.paths["program"] = self._cmake(built, fresh, "bin/plasma-glance-service")

    def _plasma_ambient(self, built: Built, fresh: bool) -> None:
        # The test hooks give the service an idle source the tests drive (a FIFO) instead of the
        # compositor's idle notifications; release builds have it off.
        program = "src/service/plasma-ambient-service"
        built.paths["program"] = self._cmake(built, fresh, program, "-DAMBIENT_TEST_HOOKS=ON")
        built.paths["endpoints"] = built.source / "tests" / "fixtures" / "endpoints-offline.json"

    def _plasma_assist(self, built: Built, fresh: bool) -> None:
        venv = self._venv("plasma-assist", fresh, str(built.source))
        built.paths["python"] = venv / "bin" / "python"

    def _bigscreen_remote(self, built: Built, fresh: bool) -> None:
        # The remote's action runner and state cache only: no evdev, no uinput, no CEC.
        library = dbus_library(built.source)
        venv = self._venv("bigscreen-remote", fresh, "--no-deps", str(built.source), library)
        built.paths["python"] = venv / "bin" / "python"


def main(argv: list[str]) -> int:
    store = Builds().store
    if argv == ["key"]:
        if store is None:
            print("cross: no store, or an environment it cannot identify", file=sys.stderr)
            return 1
        key = {"schema": SCHEMA, "environment": store.environment, "recipe": store.recipe}
        print(json.dumps(key, sort_keys=True))
        return 0
    if argv[:1] == ["import"] and len(argv) == 2:
        print(f"cross: imported {store.take(Path(argv[1])) if store else 0} bundles")
        return 0
    if argv == ["prune"]:
        variable = "BIGSCREEN_CROSS_PLAN_COMMITS"
        planned = commits(os.environ.get(variable, ""), variable)
        if not planned:
            raise ValueError(f"{variable} is empty: everything would be dropped")
        print(f"cross: dropped {store.prune(planned) if store else 0} bundles")
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
