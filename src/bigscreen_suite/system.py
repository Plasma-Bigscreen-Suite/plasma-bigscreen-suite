"""The programs the suite runs: `systemctl --user`, `busctl --user` and the components' scripts.

Nothing here needs root. Output of scripts is passed through, never captured, so a component's own
messages reach the person unchanged.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Unit:
    """What `systemctl --user show` says about a unit."""

    load: str  # loaded, not-found, masked, error, unknown (systemctl not usable)
    active: str  # active, inactive, failed, activating, ...
    file: str  # enabled, disabled, static, masked, "" when there is no unit file

    @property
    def missing(self) -> bool:
        return self.load != "loaded"

    @property
    def enabled(self) -> bool:
        return self.file in ("enabled", "enabled-runtime", "linked")


class System:
    def __init__(self, environ: Mapping[str, str], run=subprocess.run) -> None:
        self.environ = dict(environ)
        self._run = run

    def _capture(self, argv: Sequence[str]) -> tuple[int, str]:
        try:
            done = self._run(
                list(argv),
                env=self.environ,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as error:
            return 127, str(error)
        return done.returncode, done.stdout

    def unit(self, name: str) -> Unit:
        code, out = self._capture(
            ["systemctl", "--user", "show", "--property=LoadState,ActiveState,UnitFileState", name]
        )
        values = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
        if code != 0 or "LoadState" not in values:
            return Unit("unknown", "unknown", "")
        return Unit(values["LoadState"], values.get("ActiveState", ""), values.get("UnitFileState", ""))

    def systemctl(self, *args: str) -> int:
        """`systemctl --user args`, its output passed through; 127 when it cannot run."""
        return self.call(["systemctl", "--user", *args])

    def call(self, argv: Sequence[str], env: Mapping[str, str] | None = None, cwd: Path | None = None) -> int:
        try:
            return self._run(
                list(argv),
                env={**self.environ, **(env or {})},
                cwd=cwd,
                stdin=subprocess.DEVNULL,
                check=False,
            ).returncode
        except (OSError, subprocess.SubprocessError) as error:
            print(f"cannot run {argv[0]}: {error}")
            return 127

    def script(self, path: Path, args: Sequence[str], env: Mapping[str, str] | None = None) -> int:
        """Run a shell script with no terminal input, so nothing can stop to ask a question."""
        return self.call(["sh", str(path), *args], env=env, cwd=path.parent)

    def bridge_status(self) -> dict | None:
        """The bridge's own `org.bigscreen.Bridge.Status.Status()` JSON; None when unavailable."""
        code, out = self._capture(
            [
                "busctl",
                "--user",
                "--json=short",
                "call",
                "org.bigscreen.Bridge",
                "/org/bigscreen/Bridge",
                "org.bigscreen.Bridge.Status",
                "Status",
            ]
        )
        try:
            status = json.loads(json.loads(out)["data"][0]) if code == 0 else None
        except (ValueError, KeyError, IndexError, TypeError):
            return None
        return status if isinstance(status, dict) else None

    def output(self, argv: Sequence[str]) -> str | None:
        """A command's standard output when it succeeds."""
        code, out = self._capture(argv)
        return out if code == 0 else None
