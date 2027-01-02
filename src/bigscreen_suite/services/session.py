"""The graphical session as the services need it: its environment, and whether it is still there.

A session is there while the Wayland socket it names exists. Service managers that start before the
desktop (runit, dinit) do not know its variables, so the desktop's autostart hands them over in
`session.json` under XDG_RUNTIME_DIR, readable by the user only and gone with the login.
"""

from __future__ import annotations

import contextlib
import os
from collections.abc import Mapping
from pathlib import Path

from .. import state
from ..paths import NAME

FILE = "session.json"
LOGINS = Path("/run/user")
# A shell's own bookkeeping, and what would make a service believe systemd or a terminal runs it.
NOT_HANDED_OVER = ("_", "SHLVL", "PWD", "OLDPWD", "TERM", "INVOCATION_ID", "JOURNAL_STREAM", "NOTIFY_SOCKET")


def runtime(environ: Mapping[str, str], fallback: Path) -> Path:
    """The folder for sockets and what must not outlive the login. A shell that does not name it (over
    ssh, from cron) finds the one every login has, as the probe does; in `fallback` without one."""
    named = environ.get("XDG_RUNTIME_DIR", "")
    if named.startswith("/"):
        return Path(named) / NAME
    login = LOGINS / str(os.getuid())
    with contextlib.suppress(OSError):
        if login.is_dir() and login.stat().st_uid == os.getuid():
            return login / NAME
    return fallback / "run"


def private(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    return folder


def display(environ: Mapping[str, str]) -> Path | None:
    """The Wayland socket the environment names; None when it names none."""
    name = environ.get("WAYLAND_DISPLAY", "")
    folder = environ.get("XDG_RUNTIME_DIR", "")
    if not name or not (name.startswith("/") or folder.startswith("/")):
        return None
    return Path(folder or "/") / name  # an absolute name replaces the folder


def alive(environ: Mapping[str, str]) -> bool:
    socket = display(environ)
    return socket is not None and socket.exists()


def hand_over(environ: Mapping[str, str], folder: Path) -> None:
    kept = {name: value for name, value in environ.items() if name not in NOT_HANDED_OVER}
    state.write(private(folder) / FILE, kept)


def handed_over(folder: Path) -> dict[str, str]:
    """The environment of the session that is there now; {} when there is none."""
    found = {k: v for k, v in state.read(folder / FILE).items() if isinstance(v, str)}
    return found if alive(found) else {}


def of_desktop(ctx) -> dict[str, str]:
    """The environment of the user's running session, from here or from the shell's process (an
    install over ssh); {} when none runs."""
    own = dict(ctx.system.environ)
    if alive(own):
        return own
    for environ, _ in ctx.host().shell_environments():
        found = {**own, **environ}
        if alive(found):
            return found
    return {}


def pipewire(environ: Mapping[str, str]) -> bool:
    return os.path.exists(os.path.join(environ.get("XDG_RUNTIME_DIR", ""), "pipewire-0"))
