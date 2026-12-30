"""What every command needs: paths, the tested set, the programs it runs, and the network."""

from __future__ import annotations

import contextlib
import platform
import shutil
import sys
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from importlib import resources

from . import fetch, instructions, probe, requirements, state, versions
from .paths import Paths
from .system import System

SUITE_REPO = "plasma-bigscreen-suite"


@dataclass
class Context:
    paths: Paths
    versions: versions.VersionSet
    system: System
    fetcher: fetch.Fetcher
    github: str
    out: Callable[[str], None] = print
    python: str = sys.executable
    # Where the shared libraries are (Qt's, KDE Frameworks'); None: where the probe finds them.
    libdirs: tuple[str, ...] | None = None
    data: object = field(default_factory=lambda: resources.files(__package__) / "data")
    machine: str = field(default_factory=platform.machine)
    _facts: dict | None = None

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
            libdirs=tuple(filter(None, environ.get("BIGSCREEN_SUITE_LIBDIRS", "").split(":"))) or None,
        )

    def host(self) -> probe.Host:
        """This system as the probe reads it, for one question or a few asked together."""
        return probe.Host(self.system.environ, self.libdirs)

    def facts(self) -> dict:
        """The probe's facts, asked for once per command."""
        if self._facts is None:
            self._facts = probe.report(self.system.environ, libdirs=self.libdirs)["facts"]
        return self._facts

    def guide(self) -> instructions.Guide:
        """The package instructions in this system's words."""
        known = instructions.load((self.data / "capabilities.toml").read_text(encoding="utf-8"))
        return instructions.Guide(self.facts(), known)

    def declarations(self) -> dict:
        """What each component and application needs, by repository name."""
        return requirements.load((self.data / "requirements.json").read_text(encoding="utf-8"))

    @property
    def enforce(self) -> bool:
        """Whether a component this system cannot run is refused, rather than advised about."""
        return self.system.environ.get("BIGSCREEN_SUITE_ENFORCE", "0") not in ("", "0")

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


def library_version(host: probe.Host, name: str) -> tuple[bool, str]:
    """Whether the shared library `name` (libX.so.6) is here, and its version ("" unknown)."""
    return host.library(name) is not None, host.library_version(name)["value"] or ""


def runtime_qt(ctx: Context, host: probe.Host | None = None) -> str | None:
    """The Qt version programs run with, from where libQt6Core.so.6 points."""
    return library_version(host or ctx.host(), "libQt6Core.so.6")[1] or None
