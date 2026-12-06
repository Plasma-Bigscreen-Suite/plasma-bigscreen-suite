"""What the suite knows about each component: where it lives and where it keeps its own records.

Everything here only reads what each component writes for itself (its release link, its update
record, its settings); the suite keeps no copy and never decides in a component's place.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from . import state
from .paths import Paths
from .system import Unit

RELEASE = re.compile(r"\d+\.\d+\.\d+")


@dataclass(frozen=True)
class LastUpdate:
    checked: str = ""
    result: str = ""
    staged: str = ""
    reason: str = ""


@dataclass(frozen=True)
class Component:
    repo: str
    key: str  # for --only, and the bridge's snapshot key
    title: str
    settings_app: str
    xdg: bool  # its folders follow XDG_DATA_HOME and XDG_CONFIG_HOME (the bridge's do not)
    record: str  # its update record, relative to its data folder
    uninstall: tuple[str, ...]  # its own uninstaller, relative to its data folder; () when none
    secrets: tuple[str, ...] = ()  # files in its config folder that only the user may read
    private_config: bool = False  # its config folder must be 0700
    build_info: str = ""  # what its prebuilt binaries need, relative to its data folder
    overlay: str = ""  # Assist's overlay binary, absent when it could not run with this Qt

    @property
    def service(self) -> str:
        return f"{self.repo}.service"

    @property
    def timer(self) -> str:
        return f"{self.repo}-update.timer"

    @property
    def updater(self) -> str:
        return f"{self.repo}-update.service"

    def data(self, paths: Paths) -> Path:
        return (paths.data if self.xdg else paths.home / ".local/share") / self.repo

    def config(self, paths: Paths) -> Path:
        return (paths.config if self.xdg else paths.home / ".config") / self.repo

    def installed(self, paths: Paths) -> str | None:
        """The installed release: where `current` (the bridge: `venv`) points; "unknown" when that
        is not a release folder (an install older than release folders); None when not installed."""
        link = self.data(paths) / ("current" if self.xdg else "venv")
        if not link.exists():
            return None
        match = RELEASE.match(link.resolve().name)
        return match[0] if match else "unknown"

    def last_update(self, paths: Paths) -> LastUpdate:
        """What the component's own updater wrote about its last run."""
        raw = state.read(self.data(paths) / self.record)
        if self.repo == "bigscreen-bridge":
            failed = raw.get("failed")
            return LastUpdate(result=f"release {failed} failed and is skipped" if failed else "")
        staged = raw.get("staged")
        if isinstance(staged, dict):  # Assist: {"version", "reason"}
            raw = {**raw, "staged": staged.get("version", ""), "reason": staged.get("reason", "")}
        result = " ".join(str(raw.get(k) or "") for k in ("result", "message")).strip()
        return LastUpdate(
            str(raw.get("checked") or ""), result, str(raw.get("staged") or ""), str(raw.get("reason") or "")
        )

    def automatic(self, paths: Paths, timer: Unit) -> bool:
        """The component's own "automatic updates" setting.

        The bridge keeps it in config.json (`update.auto`, on unless false). Glance, Ambient and
        Assist keep no separate value: their settings switch turns the timer's unit file on or off,
        so the unit file state is the setting.
        """
        if self.repo == "bigscreen-bridge":
            update = state.read(self.config(paths) / "config.json").get("update")
            return not (isinstance(update, dict) and update.get("auto") is False)
        return timer.enabled

    def one_line(self, organization: str) -> str:
        asset = "install.sh" if self.repo == "bigscreen-bridge" else "get.sh"
        return (
            f"curl -fsSL https://github.com/{organization}/{self.repo}/releases/latest/download/{asset} | sh"
        )


COMPONENTS = (
    Component(
        "bigscreen-bridge",
        "bridge",
        "Bigscreen Bridge",
        "Bridge Status",
        xdg=False,
        record="update-state.json",
        uninstall=(),
        secrets=("config.json",),
        private_config=True,
    ),
    Component(
        "plasma-glance",
        "glance",
        "Plasma Glance",
        "Glance Settings",
        xdg=True,
        record="update-state.json",
        uninstall=("current/share/plasma-glance/install.sh", "--uninstall"),
        build_info="current/share/plasma-glance/BUILD-INFO",
    ),
    Component(
        "plasma-ambient",
        "ambient",
        "Plasma Ambient",
        "Ambient Settings",
        xdg=True,
        record="update-state.json",
        uninstall=("current/share/plasma-ambient/install.sh", "--uninstall"),
        build_info="current/share/plasma-ambient/BUILD_INFO",
    ),
    Component(
        "plasma-assist",
        "assist",
        "Plasma Assist",
        "Assist Settings",
        xdg=True,
        record="state/update.json",
        uninstall=("current/share/plasma-assist/packaging/install.sh", "--uninstall"),
        secrets=("credentials.json",),
        private_config=True,
        overlay="current/bin/plasma-assist-overlay",
    ),
)
BY_KEY = {c.key: c for c in COMPONENTS}


class UsageError(ValueError):
    """A command line the suite cannot act on; exit status 2."""


def select(only: str | None) -> list[Component]:
    """The components named in `--only a,b` (keys or repository names), else all of them."""
    if not only:
        return list(COMPONENTS)
    names = {c.repo: c for c in COMPONENTS} | BY_KEY
    chosen = []
    for word in only.split(","):
        word = word.strip()
        if word in ("remote", "bigscreen-remote"):
            raise UsageError(
                "the suite does not install bigscreen-remote: its releases have no SHA256SUMS to "
                "check; see https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote#install"
            )
        if word not in names:
            raise UsageError(f"unknown component {word!r}; choose from {', '.join(BY_KEY)}")
        if names[word] not in chosen:
            chosen.append(names[word])
    return [c for c in COMPONENTS if c in chosen]
