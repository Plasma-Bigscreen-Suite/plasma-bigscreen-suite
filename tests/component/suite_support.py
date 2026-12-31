"""A television for the installer's component tests: private HOME, stub systemctl, fake releases."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from bigscreen_suite import fetch, versions
from bigscreen_suite.context import Context
from bigscreen_suite.paths import Paths
from bigscreen_suite.system import System
from tests.fixtures import platforms, releases


@dataclass
class Television:
    root: Path
    env: dict[str, str]
    ctx: Context
    lines: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(self.lines)

    def runs_on(self, name: str) -> None:
        """Make it another system: the facts of one of tests.fixtures.platforms."""
        self.has(platforms.look(name)["facts"])

    def has(self, facts: dict) -> None:
        path = self.root / "facts.json"
        path.write_text(json.dumps({"schema": 1, "facts": facts}))
        self.ctx.system.environ["BIGSCREEN_PROBE_FACTS"] = str(path)
        self.ctx._facts = None

    def calls(self) -> list[str]:
        return releases.calls(self.env)

    def installs(self) -> list[str]:
        return releases.installs(self.env)


def television(root: Path, server, version: str = "1.0.0", publish: bool = True) -> Television:
    text = releases.publish_components(server, version) if publish else None
    env = releases.television(root, server)
    lines: list[str] = []
    ctx = Context(
        paths=Paths.from_environment(env),
        versions=versions.load(text) if text else versions.packaged(),
        system=System(env),
        fetcher=fetch.Fetcher(server.client_context(), timeout=10),
        github=server.url,
        out=lines.append,
    )
    return Television(root, env, ctx, lines)
