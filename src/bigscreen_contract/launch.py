"""Start the component under test as a process, wait for its bus name, stop it politely."""

from __future__ import annotations

import asyncio
import contextlib
import os
import signal
import tempfile
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from pathlib import Path

from dbus_next import Message, MessageType
from dbus_next.aio import MessageBus

POLL = 0.05


class LaunchFailed(RuntimeError):
    """The component did not take its bus name; the message carries its last output lines."""


async def name_owner(bus: MessageBus, name: str) -> str | None:
    """The unique name owning `name`, or None."""
    reply = await bus.call(
        Message(
            destination="org.freedesktop.DBus",
            path="/org/freedesktop/DBus",
            interface="org.freedesktop.DBus",
            member="GetNameOwner",
            signature="s",
            body=[name],
        )
    )
    if reply.message_type == MessageType.ERROR:
        return None
    return reply.body[0]


class Launcher:
    def __init__(
        self,
        argv: Sequence[str],
        env: Mapping[str, str],
        log_dir: Path | None = None,
        grace: float = 5.0,
    ) -> None:
        if not argv:
            raise ValueError("the launch command is empty")
        self.argv = list(argv)
        self.env = dict(env)
        self.grace = grace
        self.log = Path(log_dir or tempfile.mkdtemp(prefix="bigscreen-contract-log-")) / "component.log"
        self.process: asyncio.subprocess.Process | None = None

    async def _spawn(self, log: Path) -> asyncio.subprocess.Process:
        with log.open("ab") as output:
            return await asyncio.create_subprocess_exec(
                *self.argv,
                env=self.env,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=output,
                stderr=output,
                start_new_session=True,
            )

    def tail(self, lines: int = 40) -> str:
        try:
            text = self.log.read_text(encoding="utf-8", errors="replace")
        except FileNotFoundError:
            return ""
        return "\n".join(text.splitlines()[-lines:])

    async def start(self, bus: MessageBus, bus_name: str, timeout: float = 15.0) -> None:  # noqa: ASYNC109
        try:
            self.process = await self._spawn(self.log)
        except OSError as error:
            raise LaunchFailed(f"cannot start {self.argv[0]}: {error.strerror}") from None
        deadline = time.monotonic() + timeout
        while True:
            if await name_owner(bus, bus_name) is not None:
                return
            if self.process.returncode is not None:
                problem = f"exited with status {self.process.returncode}"
                break
            if time.monotonic() > deadline:
                await self.stop()
                problem = f"did not own {bus_name} within {timeout:g} s"
                break
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self.process.wait(), POLL)
        raise LaunchFailed(f"{self.argv[0]} {problem}. Its last output:\n{self.tail()}")

    async def _stop(self, process: asyncio.subprocess.Process) -> int:
        if process.returncode is None:
            # SIGTERM first: a coverage-instrumented binary writes its data at a clean exit.
            process.send_signal(signal.SIGTERM)
            try:
                await asyncio.wait_for(process.wait(), self.grace)
            except TimeoutError:
                os.killpg(process.pid, signal.SIGKILL)
                await process.wait()
        return process.returncode  # type: ignore[return-value]

    async def stop(self) -> int:
        """SIGTERM, wait, SIGKILL; the exit status (negative for a signal)."""
        if self.process is None:
            return 0
        return await self._stop(self.process)

    async def start_second(
        self, wait: float = 5.0, watch: Callable[[], Awaitable[None]] | None = None
    ) -> int:
        """Start a second instance: its exit status within `wait` seconds, else -1 (then killed).

        `watch` is awaited while the second instance runs; an exception from it stops the wait
        (the second instance is killed either way)."""
        process = await self._spawn(self.log.with_name("second.log"))
        deadline = time.monotonic() + wait
        try:
            while time.monotonic() < deadline:
                with contextlib.suppress(TimeoutError):
                    return await asyncio.wait_for(process.wait(), POLL)
                if watch is not None:
                    await watch()
            return -1
        finally:
            if process.returncode is None:
                os.killpg(process.pid, signal.SIGKILL)
                await process.wait()
