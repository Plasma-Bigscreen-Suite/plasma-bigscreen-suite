"""Every place the suite reads or writes, from the environment (HOME and the XDG variables)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

NAME = "bigscreen-suite"
TIMER = "bigscreen-suite-update.timer"
SERVICE = "bigscreen-suite-update.service"


def _xdg(environ: Mapping[str, str], name: str, default: Path) -> Path:
    value = environ.get(name, "")
    # The XDG specification ignores relative values.
    return Path(value) if value.startswith("/") else default


@dataclass(frozen=True)
class Paths:
    home: Path
    data: Path
    config: Path
    state_home: Path

    @classmethod
    def from_environment(cls, environ: Mapping[str, str]) -> Paths:
        home = Path(environ.get("HOME") or Path.home())
        return cls(
            home=home,
            data=_xdg(environ, "XDG_DATA_HOME", home / ".local/share"),
            config=_xdg(environ, "XDG_CONFIG_HOME", home / ".config"),
            state_home=_xdg(environ, "XDG_STATE_HOME", home / ".local/state"),
        )

    @property
    def bin(self) -> Path:
        return self.home / ".local/bin"

    @property
    def units(self) -> Path:
        return self.config / "systemd/user"

    @property
    def suite(self) -> Path:
        return self.data / NAME

    @property
    def releases(self) -> Path:
        return self.suite / "releases"

    @property
    def current(self) -> Path:
        return self.suite / "current"

    @property
    def state(self) -> Path:
        return self.suite / "state"

    @property
    def launcher(self) -> Path:
        return self.bin / NAME

    @property
    def program(self) -> Path:
        """The installed command, through `current`, so a switch of releases needs no rewrite."""
        return self.current / f"{NAME}.pyz"
