"""What the suite knows about each component: where it lives and where it keeps its own records.

Everything here only reads what each component writes for itself (its release link, its update
record, its settings); the suite keeps no copy and never decides in a component's place.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from . import state
from .instructions import Guide
from .paths import Paths
from .system import System, Unit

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
    # What makes its installer build the programs from the release's source, never touching the
    # prebuilt ones: options for it, and variables.
    build_args: tuple[str, ...] = ()
    build_env: tuple[tuple[str, str], ...] = ()
    on_bridge: bool = True  # the bridge reports whether it sees it on the session bus
    # Where its settings screen's QML is installed, relative to its data folder ("{release}": the
    # installed release); "" when its screen is not one that can import KDE Bigscreen UI.
    screen: str = ""
    # The file, relative to its data folder, that says its automatic updates were declined; "" when it
    # writes none.
    declined: str = ""
    # The file there that says its first install did not get as far as its timer; "" when it writes none.
    unfinished: str = ""

    @property
    def compiled(self) -> bool:
        """Whether its releases bring compiled programs."""
        return bool(self.build_info or self.overlay)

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
        if self.repo == "bigscreen-remote":
            # No release folders: the version is the one installed into its virtual environment.
            found = sorted(
                (self.data(paths) / "venv").glob("lib/python3*/site-packages/bigscreen_remote-*.dist-info")
            )
            if not found:
                return None
            match = RELEASE.match(found[-1].name.removeprefix("bigscreen_remote-"))
            return match[0] if match else "unknown"
        link = self.data(paths) / ("current" if self.xdg else "venv")
        if not link.exists():
            return None
        match = RELEASE.match(link.resolve().name)
        return match[0] if match else "unknown"

    def screen_folder(self, paths: Paths) -> Path | None:
        """The installed screen's QML folder; None when not installed or it has no such screen."""
        release = self.installed(paths)
        if not self.screen or release is None:
            return None
        return self.data(paths) / self.screen.format_map({"release": release})

    def last_update(self, paths: Paths) -> LastUpdate:
        """What the component's own updater wrote about its last run."""
        if not self.record:
            return LastUpdate()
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

    def switched_off(self, paths: Paths, timer: Unit, never_on: bool = False) -> bool:
        """Whether somebody switched its automatic updates off. Its setting and its timer know best;
        where nothing has the timer, the note that its installer left says it. Of one that is not
        installed only the note counts: its first install broke off, and uninstalling forgets it.
        `never_on`: switching its timer on failed or was not reached, so that it is off says nothing."""
        if self.installed(paths) is not None:
            if self.repo == "bigscreen-bridge" and not self.automatic(paths, timer):
                return True
            if timer.enabled:
                return False
            if timer.off and not (never_on and timer.file == "disabled"):
                return True
        return bool(self.declined) and (self.data(paths) / self.declined).exists()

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
        screen="releases/{release}/bigscreen-status",
    ),
    Component(
        "bigscreen-remote",
        "remote",
        "Bigscreen Remote",
        "Remote Settings",
        xdg=True,
        record="",  # its nightly update writes no record; it logs to the journal
        uninstall=("uninstall.sh",),
        on_bridge=False,
        screen="ui",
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
        build_args=("--from-source",),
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
        build_env=(("PLASMA_AMBIENT_FORCE_SOURCE", "1"),),
        declined="no-auto-update",
        unfinished="unfinished",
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
        build_args=("--overlay", ""),  # without an archive it builds the overlay, or goes without
    ),
)
BY_KEY = {c.key: c for c in COMPONENTS}


class UsageError(ValueError):
    """A command line the suite cannot act on; exit status 2."""


def remote_root_steps(system: System, guide: Guide) -> list[str]:
    """The root commands Bigscreen Remote still needs here, as its own install.sh says: the
    `input` group, a writable uinput. The suite prints them.

    BIGSCREEN_REMOTE_GROUPS and BIGSCREEN_REMOTE_UINPUT stand in for `id -nG` and /dev/uinput, as
    they do for Bigscreen Remote's own install.sh.
    """
    environ = system.environ
    groups = environ.get("BIGSCREEN_REMOTE_GROUPS") or system.output(["id", "-nG"]) or ""
    uinput = environ.get("BIGSCREEN_REMOTE_UINPUT", "/dev/uinput")
    steps = []
    if "input" not in groups.split():
        user = (system.output(["id", "-un"]) or "").strip() or "$(id -un)"
        steps.append(guide.join_input(user))
    if not os.access(uinput, os.W_OK):
        steps += guide.open_uinput(uinput)
    return steps
