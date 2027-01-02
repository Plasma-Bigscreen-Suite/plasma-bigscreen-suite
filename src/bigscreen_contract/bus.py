"""A private session bus for the kit and the environment its children get.

The bus has its own `dbus-daemon` with a config that lists no service directories, so D-Bus
activation can never start a service installed on the machine (on a television that would be the
real component, on the real display). `dbus-run-session` alone does not give this: it uses the
standard session config, which activates installed services.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import tempfile
from collections.abc import Mapping
from pathlib import Path

from dbus_next.aio import MessageBus

CONFIG = """<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig>
  <type>session</type>
  <listen>unix:dir={directory}</listen>
  <auth>EXTERNAL</auth>
  <policy context="default">
    <allow send_destination="*" eavesdrop="true"/>
    <allow eavesdrop="true"/>
    <allow own="*"/>
  </policy>
</busconfig>
"""

# Variables that would let a child reach the real session or the real display.
REMOVED = ("WAYLAND_DISPLAY", "DISPLAY", "DBUS_STARTER_ADDRESS", "DBUS_STARTER_BUS_TYPE", "WAYLAND_SOCKET")


class BusUnavailable(RuntimeError):
    """No private bus can be started on this machine."""


def child_environment(
    address: str,
    root: Path,
    extra: Mapping[str, str] = {},
    base: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """The scrubbed environment of a process started by the kit: this bus, no display, fresh
    XDG folders and HOME under `root`, then `extra` on top."""
    env = {k: v for k, v in (os.environ if base is None else base).items() if k not in REMOVED}
    folders = {
        "HOME": "home",
        "XDG_RUNTIME_DIR": "runtime",
        "XDG_CONFIG_HOME": "config",
        "XDG_DATA_HOME": "data",
        "XDG_CACHE_HOME": "cache",
        "XDG_STATE_HOME": "state",
    }
    for variable, name in folders.items():
        folder = root / name
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        env[variable] = str(folder)
    env["DBUS_SESSION_BUS_ADDRESS"] = address
    env["QT_QPA_PLATFORM"] = "offscreen"
    env.update(extra)
    return env


class PrivateBus:
    """`async with PrivateBus() as bus:` starts a dbus-daemon and removes everything on exit."""

    def __init__(self, daemon: str = "dbus-daemon", start_timeout: float = 10.0) -> None:
        self.daemon = daemon
        self.start_timeout = start_timeout
        self.address = ""
        self._directory: Path | None = None  # until it starts; never the working directory
        self.process: asyncio.subprocess.Process | None = None

    @property
    def directory(self) -> Path:
        if self._directory is None:
            raise BusUnavailable("the private bus was not started")
        return self._directory

    @property
    def runtime_dir(self) -> Path:
        return self.directory / "children" / "runtime"

    async def __aenter__(self) -> PrivateBus:
        executable = shutil.which(self.daemon)
        if executable is None:
            raise BusUnavailable(f"{self.daemon} is not installed")
        self._directory = Path(tempfile.mkdtemp(prefix="bigscreen-contract-"))
        config = self.directory / "bus.conf"
        config.write_text(CONFIG.format(directory=self.directory), encoding="utf-8")
        self.process = await asyncio.create_subprocess_exec(
            executable,
            f"--config-file={config}",
            "--nofork",
            "--print-address=1",
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
        )
        try:
            line = await asyncio.wait_for(self.process.stdout.readline(), self.start_timeout)  # type: ignore[union-attr]
        except TimeoutError:
            line = b""
        self.address = line.decode().strip()
        if not self.address:
            await self.__aexit__(None, None, None)
            raise BusUnavailable(f"{self.daemon} printed no address")
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self.process is not None and self.process.returncode is None:
            self.process.terminate()
            await self.process.wait()
        if self._directory is not None:
            shutil.rmtree(self._directory, ignore_errors=True)

    async def connect(self) -> MessageBus:
        return await MessageBus(bus_address=self.address, negotiate_unix_fd=True).connect()

    def environment(self, extra: Mapping[str, str] = {}) -> dict[str, str]:
        return child_environment(self.address, self.directory / "children", extra)
