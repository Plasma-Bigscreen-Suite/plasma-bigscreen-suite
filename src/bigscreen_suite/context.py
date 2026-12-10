"""What every command needs: paths, the tested set, the programs it runs, and the network."""

from __future__ import annotations

import contextlib
import platform
import shutil
import sys
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path

from . import fetch, state, versions
from .paths import Paths
from .system import System

SUITE_REPO = "plasma-bigscreen-suite"
# Where the shared libraries are (Qt's, KDE Frameworks'), Debian-family first, both architectures.
LIBDIRS = ("/usr/lib/x86_64-linux-gnu", "/usr/lib/aarch64-linux-gnu", "/usr/lib64", "/usr/lib")


@dataclass
class Context:
    paths: Paths
    versions: versions.VersionSet
    system: System
    fetcher: fetch.Fetcher
    github: str
    out: Callable[[str], None] = print
    python: str = sys.executable
    libdirs: tuple[str, ...] = LIBDIRS
    data: object = field(default_factory=lambda: resources.files(__package__) / "data")
    machine: str = field(default_factory=platform.machine)

    @classmethod
    def from_environment(cls, environ: Mapping[str, str]) -> Context:
        return cls(
            paths=Paths.from_environment(environ),
            versions=versions.packaged(),
            system=System(environ),
            fetcher=fetch.Fetcher(),
            github=fetch.github(environ),
            # BIGSCREEN_SUITE_LIBDIRS (folders separated by ":") stands in for the system's library
            # folders, as BIGSCREEN_REMOTE_GROUPS stands in for `id -nG`: tests use it.
            libdirs=tuple(filter(None, environ.get("BIGSCREEN_SUITE_LIBDIRS", "").split(":"))) or LIBDIRS,
        )

    @contextlib.contextmanager
    def locked(self) -> Iterator[None]:
        """Hold the suite's lock (state.locked) for the block, starting with an empty download
        folder: only the lock holder downloads, and a command stopped halfway (SIGTERM at
        shutdown) leaves what it was downloading or installing there."""
        with state.locked(self.paths.state):
            shutil.rmtree(self.paths.suite / "download", ignore_errors=True)
            yield

    def releases(self, repo: str) -> str:
        return f"{self.github}/{self.versions.organization}/{repo}/releases"


def library_version(ctx: Context, name: str) -> tuple[bool, str]:
    """Whether the shared library `name` (libX.so.6) is in one of `ctx.libdirs`, and the version
    that the file it points to carries in its name ("" when that is not a version)."""
    for folder in ctx.libdirs:
        library = Path(folder) / name
        if library.exists():
            # libX.so.6 points to libX.so.6.12.0: the version follows "libX.so.".
            version = library.resolve().name.removeprefix(name.rsplit(".", 1)[0] + ".")
            return True, version if versions.VERSION.fullmatch(version) else ""
    return False, ""


def runtime_qt(ctx: Context) -> str | None:
    """The Qt version programs run with, from where libQt6Core.so.6 points."""
    return library_version(ctx, "libQt6Core.so.6")[1] or None
