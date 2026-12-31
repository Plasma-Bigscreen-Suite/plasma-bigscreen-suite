"""A logged-in Plasma session as the services see it: a Wayland socket, its variables, and what the
desktop's autostart starts. The folder is a short one, because a socket's path may have 108 bytes."""

from __future__ import annotations

import configparser
import os
import shlex
import socket
import subprocess
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from pathlib import Path


def until(what: Callable[[], object], seconds: float = 20, step: float = 0.05) -> bool:
    """Wait for `what` to hold; whether it did."""
    end = time.monotonic() + seconds
    while not what():
        if time.monotonic() > end:
            return False
        time.sleep(step)
    return True


@contextmanager
def short_folder() -> Iterator[Path]:
    with tempfile.TemporaryDirectory(prefix="bs-", dir="/tmp", ignore_cleanup_errors=True) as folder:
        yield Path(folder).resolve()


class Session:
    """Logs in and out of the television whose environment this is."""

    def __init__(self, env: dict[str, str]) -> None:
        self.env = env
        self.number = 0
        self.children: list[subprocess.Popen] = []

    @property
    def display(self) -> Path:
        return Path(self.env["XDG_RUNTIME_DIR"]) / self.env["WAYLAND_DISPLAY"]

    @property
    def entries(self) -> list[Path]:
        folder = Path(self.env["XDG_CONFIG_HOME"]) / "autostart"
        return sorted(folder.glob("bigscreen-suite*.desktop"))

    def login(self) -> None:
        """A new Wayland socket, and every entry of the suite in the autostart folder is run."""
        self.number += 1
        self.env["WAYLAND_DISPLAY"] = f"wayland-{self.number}"
        with socket.socket(socket.AF_UNIX) as server:
            server.bind(str(self.display))
        for entry in self.entries:
            parsed = configparser.ConfigParser(interpolation=None, strict=False)
            parsed.optionxform = str
            parsed.read(entry, encoding="utf-8")
            argv = shlex.split(parsed["Desktop Entry"]["Exec"].replace("%%", "%"))
            self.children.append(subprocess.Popen(argv, env=dict(self.env), start_new_session=True))

    def logout(self) -> None:
        with suppress(FileNotFoundError):
            self.display.unlink()
        for child in self.children:
            child.wait(timeout=40)
        self.children.clear()


def processes(marker: str) -> list[int]:
    """The processes whose command line has `marker` (a private folder's name)."""
    if Path("/proc/self/cmdline").exists():
        rows = []
        for path in Path("/proc").glob("[0-9]*/cmdline"):
            with suppress(OSError):  # it ended meanwhile
                rows.append((path.parent.name, path.read_bytes().decode(errors="replace")))
    else:
        done = subprocess.run(["ps", "-A", "-o", "pid=,args="], capture_output=True, text=True, check=True)
        rows = [line.strip().partition(" ")[::2] for line in done.stdout.splitlines()]
    return [int(pid) for pid, args in rows if marker in args and int(pid) != os.getpid()]
