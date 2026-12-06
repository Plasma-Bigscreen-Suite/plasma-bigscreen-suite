"""The kit's session: a bus, the fake peers, the component, and an event loop in a thread.

The loop runs for the whole session, so the fake bridge and screensaver answer the component at
any time, also between two checks.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import shutil
import tempfile
import threading
from collections.abc import Coroutine, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dbus_next.aio import MessageBus

from . import spec
from .bus import BusUnavailable, PrivateBus, child_environment
from .client import Target
from .fakes.bridge import FakeBridge
from .fakes.screensaver import FakeScreenSaver
from .fakes.service import NameTaken, connect
from .launch import Launcher
from .registry import Check, Result, run_check


class SetupError(RuntimeError):
    """The kit could not reach or start the component; the message says what to change."""


@dataclass
class Options:
    component: str
    launch: Sequence[str] | None = None
    env: Mapping[str, str] = field(default_factory=dict)
    bus_address: str | None = None
    session: bool = False
    bus_name: str | None = None
    trusted_origin: str | None = None
    bridge: bool = True
    lock: bool = True
    launch_timeout: float = 15.0


def parse_env(pairs: Sequence[str]) -> dict[str, str]:
    env = {}
    for pair in pairs:
        key, separator, value = pair.partition("=")
        if not separator or not key:
            raise SetupError(f"--env takes KEY=VALUE, not {pair!r}")
        env[key] = value
    return env


class Runtime:
    def __init__(self, options: Options) -> None:
        if options.component not in spec.SPECS:
            raise SetupError(f"unknown component {options.component!r}: one of {', '.join(spec.SPECS)}")
        if options.bus_address and options.session:
            raise SetupError("pass --bus-address or --session, not both")
        if not options.launch and not options.bus_address and not options.session:
            raise SetupError(
                "nothing to test: pass --launch with the component's command, or --bus-address / --session "
                "for a component that is already running"
            )
        self.options = options
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, name="bigscreen-contract", daemon=True)
        self.private: PrivateBus | None = None
        self.connections: list[MessageBus] = []
        self.launcher: Launcher | None = None
        self.target: Target | None = None
        self.scratch: Path | None = None

    def _wait(self, coroutine: Coroutine[Any, Any, Any]) -> Any:
        return asyncio.run_coroutine_threadsafe(coroutine, self.loop).result()

    def start(self) -> Target:
        self.thread.start()
        try:
            self.target = self._wait(self._start())
        except BaseException:
            self.stop()
            raise
        return self.target

    def run(self, entry: Check) -> Result:
        return self._wait(run_check(entry, self.target))

    def stop(self) -> None:
        if self.thread.is_alive():
            self._wait(self._stop())
            self.loop.call_soon_threadsafe(self.loop.stop)
            self.thread.join()
        self.loop.close()

    async def _connect(self, address: str) -> MessageBus:
        bus = await connect(address)
        self.connections.append(bus)
        return bus

    async def _start(self) -> Target:
        options = self.options
        component = spec.SPECS[options.component]
        if options.bus_address:
            address = options.bus_address
        elif options.session:
            address = os.environ.get("DBUS_SESSION_BUS_ADDRESS", "")
            if not address:
                raise SetupError("--session needs DBUS_SESSION_BUS_ADDRESS")
        else:
            bus = PrivateBus()
            try:
                await bus.__aenter__()
            except BusUnavailable as error:
                raise SetupError(f"no private bus: {error}") from None
            self.private = bus
            address = self.private.address
        try:
            kit = await self._connect(address)
        except Exception as error:
            raise SetupError(f"cannot connect to the bus {address}: {error}") from None
        reasons: dict[str, str] = {}
        screensaver = bridge = None
        if options.lock:
            try:
                screensaver = await FakeScreenSaver(await self._connect(address)).start()
            except NameTaken:
                reasons["lock"] = "org.freedesktop.ScreenSaver already has an owner on this bus"
        else:
            reasons["lock"] = "turned off with --no-lock"
        if options.bridge:
            try:
                bridge = await FakeBridge(await self._connect(address)).start()
            except NameTaken:
                reasons["bridge"] = "org.bigscreen.Bridge already has an owner on this bus"
        else:
            reasons["bridge"] = "turned off with --no-bridge"
        bus_name = options.bus_name or component.bus_name
        if options.launch:
            self.scratch = Path(tempfile.mkdtemp(prefix="bigscreen-contract-"))
            if self.private is not None:
                env = self.private.environment(options.env)
            else:
                env = child_environment(address, self.scratch, options.env)
            self.launcher = Launcher(options.launch, env, self.scratch)
            try:
                await self.launcher.start(kit, bus_name, options.launch_timeout)
            except Exception as error:
                raise SetupError(str(error)) from None
        target = Target(
            kit,
            component,
            bus_name=bus_name,
            bridge=bridge,
            screensaver=screensaver,
            launcher=self.launcher,
            trusted_origin=options.trusted_origin,
            peers=lambda: self._connect(address),
            reasons=reasons,
        )
        try:
            return await target.open()
        except AssertionError as error:
            raise SetupError(str(error)) from None

    async def _stop(self) -> None:
        if self.target is not None:
            self.target.close()
        if self.launcher is not None:
            await self.launcher.stop()
        for bus in self.connections:
            with contextlib.suppress(Exception):
                bus.disconnect()
        if self.private is not None:
            await self.private.__aexit__(None, None, None)
        if self.scratch is not None:
            shutil.rmtree(self.scratch, ignore_errors=True)
