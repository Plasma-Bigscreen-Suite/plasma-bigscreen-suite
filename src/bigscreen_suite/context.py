"""What every command needs: paths, the tested set, the programs it runs, and the network."""

from __future__ import annotations

import contextlib
import platform
import shutil
import sys
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from importlib import resources
from typing import TYPE_CHECKING

from . import fetch, instructions, probe, requirements, state, versions
from .paths import Paths
from .system import System

if TYPE_CHECKING:
    from .services import Backend

SUITE_REPO = "plasma-bigscreen-suite"


def say(text: str) -> None:
    """Print a line at once: what an installer prints must come after what was said before it ran, also
    when the output is a pipe or a file."""
    print(text, flush=True)


@dataclass
class Context:
    paths: Paths
    versions: versions.VersionSet
    system: System
    fetcher: fetch.Fetcher
    github: str
    out: Callable[[str], None] = say
    python: str = sys.executable
    # Where the shared libraries are (Qt's, KDE Frameworks'); None: where the probe finds them.
    libdirs: tuple[str, ...] | None = None
    data: object = field(default_factory=lambda: resources.files(__package__) / "data")
    machine: str = field(default_factory=platform.machine)
    _facts: dict | None = None
    _init: dict | None = None
    _services: Backend | None = None
    # What went wrong while working out what this system can do.
    faults: list[str] = field(default_factory=list)
    faults_told: int = 0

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

    def init_facts(self) -> dict:
        """The section that says what runs services here, for the commands that need no more."""
        if self._facts is None and self._init is None:
            self._init = {}  # nothing known: systemd, whose commands then fail and say so
            with self.guarded():
                self._init = probe.report(self.system.environ, "init", self.libdirs)["facts"]
        return self._facts or self._init or {}

    def facts(self) -> dict:
        """The probe's facts, asked for once per command."""
        if self._facts is None:
            self._facts = probe.report(self.system.environ, libdirs=self.libdirs)["facts"]
        return self._facts

    @property
    def services(self) -> Backend:
        """What runs the services here (bigscreen_suite.services)."""
        if self._services is None:
            from . import services

            self._services = services.current(self)
        return self._services

    @services.setter
    def services(self, backend: Backend) -> None:
        self._services = backend

    def guide(self) -> instructions.Guide:
        """The package instructions in this system's words. Whatever is wrong with the facts or the
        names, there is a guide: installing needs the steps for root it words."""
        facts, known = {}, instructions.NOTHING
        with self.guarded():
            facts = self.facts()
        with self.guarded():
            known = instructions.load((self.data / "capabilities.toml").read_text(encoding="utf-8"))
        return instructions.Guide(facts, known)

    @contextlib.contextmanager
    def guarded(self) -> Iterator[None]:
        """What the suite says about a system must never stop what it does there: an error in the
        block ends the block, and is kept for `advice.faults` to report, each once."""
        try:
            yield
        except Exception as error:
            text = f"{type(error).__name__}: {error}"
            if text not in self.faults:
                self.faults.append(text)

    def declarations(self) -> dict:
        """What each component and application needs, by repository name."""
        return requirements.load((self.data / "requirements.json").read_text(encoding="utf-8"))

    @property
    def enforce(self) -> bool:
        """Whether a component this system cannot run is refused, rather than advised about: only
        when BIGSCREEN_SUITE_ENFORCE says so in one of these words."""
        said = self.system.environ.get("BIGSCREEN_SUITE_ENFORCE", "")
        return said.strip().lower() in ("1", "true", "yes", "on")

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
