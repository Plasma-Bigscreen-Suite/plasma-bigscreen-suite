"""What every command needs: paths, the tested set, the programs it runs, and the network."""

from __future__ import annotations

import platform
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from importlib import resources

from . import fetch, versions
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
    libdirs: tuple[str, ...] = ("/usr/lib/x86_64-linux-gnu", "/usr/lib64", "/usr/lib")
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
        )

    def releases(self, repo: str) -> str:
        return f"{self.github}/{self.versions.organization}/{repo}/releases"
