"""Serve a fake component model on D-Bus: the contract interface, the lock and the bridge ports.

Besides the contract interface at the component's object path, every fake serves
`org.bigscreen.Testing` at `/org/bigscreen/Testing` so tests in any language can drive it. That
interface is not part of the contract and no real component has it.
"""

import asyncio
import contextlib
import json
from dataclasses import dataclass, field
from typing import Any

from dbus_next import BusType, Message, MessageType
from dbus_next.aio import MessageBus
from dbus_next.constants import NameFlag, PropertyAccess, RequestNameReply
from dbus_next.errors import DBusError
from dbus_next.service import ServiceInterface, dbus_property, method, signal

from .. import spec
from .assist_input import InputInterface, RemoteInput
from .model import ComponentModel

TESTING_NAME = "org.bigscreen.Testing"
TESTING_PATH = "/org/bigscreen/Testing"
SCREENSAVER = "org.freedesktop.ScreenSaver"
BRIDGE = "org.bigscreen.Bridge"
BRIDGE_PATH = "/org/bigscreen/Bridge"
# Section 5: callers of Begin and Guard time out no sooner than 1.5 seconds.
BRIDGE_TIMEOUT = 2.0
TICK = 0.05


class NameTaken(RuntimeError):
    """The bus name already has an owner; a fake never replaces or queues behind it."""


async def own(bus: MessageBus, name: str) -> None:
    reply = await bus.request_name(name, NameFlag.DO_NOT_QUEUE)
    if reply not in (RequestNameReply.PRIMARY_OWNER, RequestNameReply.ALREADY_OWNER):
        raise NameTaken(f"{name} already has an owner")


async def call(bus: MessageBus, message: Message, timeout: float = BRIDGE_TIMEOUT) -> Message | None:  # noqa: ASYNC109
    """A method call; None for an error, a missing peer or no answer in time."""
    try:
        reply = await asyncio.wait_for(bus.call(message), timeout)
    except TimeoutError:
        return None
    return None if reply.message_type == MessageType.ERROR else reply


class ContractInterface(ServiceInterface):
    """Section 1: Execute, StateChanged and the three read-only properties."""

    def __init__(self, model: ComponentModel) -> None:
        super().__init__(model.spec.interface)
        self.model = model

    @method()
    async def Execute(self, request: "s") -> "s":
        return await self.model.execute(request)

    @signal()
    def StateChanged(self):
        return None

    @dbus_property(access=PropertyAccess.READ)
    def Protocol(self) -> "u":
        return spec.PROTOCOL

    @dbus_property(access=PropertyAccess.READ)
    def Version(self) -> "s":
        return self.model.version

    @dbus_property(access=PropertyAccess.READ)
    def State(self) -> "s":
        return self.model.state


class AssistInterface(ContractInterface):
    """Section 4: `Origin`, the phone whose turn is on screen."""

    @dbus_property(access=PropertyAccess.READ)
    def Origin(self) -> "s":
        return self.model.origin


class TestingInterface(ServiceInterface):
    """Test hooks of the fakes (never part of the contract)."""

    def __init__(self, model: ComponentModel) -> None:
        super().__init__(TESTING_NAME)
        self.model = model

    def _guard(self, action: Any, *args: Any) -> None:
        try:
            action(*args)
        except ValueError as error:
            raise DBusError(f"{TESTING_NAME}.Error.InvalidArgs", str(error)) from None

    @method()
    def SetState(self, state: "s"):
        self._guard(self.model.force_state, state)

    @method()
    def SetLocked(self, locked: "b"):
        self.model.set_locked(locked)

    @method()
    def FailNext(self, command: "s", code: "s"):
        self._guard(self.model.fail_next, command, code)

    @method()
    async def Reset(self):
        self.model.reset()
        await self.model.settle()


class BridgePorts:
    """Glance's view of the bridge (sections 5 and 6) over the bus."""

    def __init__(self, bus: MessageBus) -> None:
        self.bus = bus

    async def _call(self, interface: str, member: str, signature: str, body: list[Any]) -> Any:
        reply = await call(
            self.bus,
            Message(
                destination=BRIDGE,
                path=BRIDGE_PATH,
                interface=f"{BRIDGE}.{interface}",
                member=member,
                signature=signature,
                body=body,
            ),
        )
        return reply.body[0] if reply is not None and reply.body else None

    async def begin(self, owner: str, reason: str) -> str | None:
        return await self._call("Interruptions", "Begin", "ss", [owner, reason])

    async def guard(self, owner: str, reason: str) -> str | None:
        return await self._call("Interruptions", "Guard", "ss", [owner, reason])

    async def end(self, interruption: str) -> None:
        await self._call("Interruptions", "End", "s", [interruption])

    async def glance(self, request: dict[str, Any]) -> dict[str, Any] | None:
        text = await self._call("Requests", "Glance", "s", [json.dumps(request)])
        if text is None:
            return None
        try:
            reply = json.loads(text)
        except ValueError:
            return None
        return reply if isinstance(reply, dict) else None


@dataclass
class Served:
    bus: MessageBus
    model: ComponentModel
    name: str
    interface: ContractInterface
    tasks: list[asyncio.Task] = field(default_factory=list)
    handler: Any = None
    remote_input: InputInterface | None = None

    async def close(self) -> None:
        if self.remote_input is not None:
            self.remote_input.close()
        for task in self.tasks:
            task.cancel()
        for task in self.tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self.bus.remove_message_handler(self.handler)
        if self.bus.connected:
            await self.bus.release_name(self.name)
            self.bus.unexport(self.model.spec.path)
            self.bus.unexport(TESTING_PATH)


async def _read_lock(bus: MessageBus, model: ComponentModel) -> None:
    """Ask for the lock. A signal that comes meanwhile is newer than the answer."""
    newer: list[Message] = []

    def heard(message: Message) -> None:
        if message.interface == SCREENSAVER and message.member == "ActiveChanged":
            newer.append(message)

    bus.add_message_handler(heard)
    reply = await call(
        bus,
        Message(destination=SCREENSAVER, path="/ScreenSaver", interface=SCREENSAVER, member="GetActive"),
    )
    bus.remove_message_handler(heard)
    if reply is not None and not newer:
        model.set_locked(bool(reply.body[0]))


async def _tick(model: ComponentModel) -> None:
    while True:
        deadline = model.next_deadline()
        delay = TICK if deadline is None else min(TICK, max(0.0, deadline - model.clock()))
        await asyncio.sleep(delay)
        model.advance()
        await model.settle()


async def serve(
    bus: MessageBus,
    model: ComponentModel,
    *,
    name: str | None = None,
    interface_class: type[ContractInterface] = ContractInterface,
) -> Served:
    """Export `model` on `bus`, own its name, follow the session lock and run its timers."""
    remote_input = InputInterface(model, bus) if isinstance(model, RemoteInput) else None
    if remote_input is not None and interface_class is ContractInterface:
        interface_class = AssistInterface
    interface = interface_class(model)

    def properties() -> dict[str, str]:
        values = {"State": model.state}
        if isinstance(interface, AssistInterface):
            values["Origin"] = model.origin
        return values

    last = properties()

    def changed() -> None:
        interface.StateChanged()
        now = properties()
        news = {name: value for name, value in now.items() if value != last[name]}
        if news:
            last.update(news)
            interface.emit_properties_changed(news)

    model.on_change = changed
    bus.export(model.spec.path, interface)
    bus.export(TESTING_PATH, TestingInterface(model))
    if remote_input is not None:
        bus.export(model.spec.path, remote_input)
    bus_name = name or model.spec.bus_name
    try:
        await own(bus, bus_name)
    except NameTaken:
        bus.unexport(model.spec.path)
        bus.unexport(TESTING_PATH)
        if remote_input is not None:
            remote_input.close()
        raise
    served = Served(bus, model, bus_name, interface)
    served.remote_input = remote_input
    loop = asyncio.get_running_loop()

    def on_message(message: Message) -> None:
        if message.message_type != MessageType.SIGNAL:
            return
        if message.interface == SCREENSAVER and message.member == "ActiveChanged":
            model.set_locked(bool(message.body[0]))
        elif message.member == "NameOwnerChanged" and message.body[0] == SCREENSAVER and message.body[2]:
            served.tasks.append(loop.create_task(_read_lock(bus, model)))

    served.handler = on_message
    bus.add_message_handler(on_message)
    for rule in (
        f"type='signal',interface='{SCREENSAVER}',member='ActiveChanged'",
        f"type='signal',sender='org.freedesktop.DBus',member='NameOwnerChanged',arg0='{SCREENSAVER}'",
    ):
        await bus.call(
            Message(
                destination="org.freedesktop.DBus",
                path="/org/freedesktop/DBus",
                interface="org.freedesktop.DBus",
                member="AddMatch",
                signature="s",
                body=[rule],
            )
        )
    await _read_lock(bus, model)
    served.tasks.append(loop.create_task(_tick(model)))
    return served


async def connect(address: str | None) -> MessageBus:
    """A connection to `address`, or to the session bus named by the environment when None."""
    if address is None:
        return await MessageBus(bus_type=BusType.SESSION, negotiate_unix_fd=True).connect()
    return await MessageBus(bus_address=address, negotiate_unix_fd=True).connect()


def build(
    key: str, bus: MessageBus, *, trusted_origins: tuple[str, ...] = (), **options: Any
) -> ComponentModel:
    """The fake model for a component key, wired to the bridge on `bus` (Glance)."""
    from .ambient import AmbientModel
    from .assist import AssistModel
    from .glance import GlanceModel

    if key == "glance":
        ports = BridgePorts(bus)
        return GlanceModel(trusted_origins=trusted_origins, interruptions=ports, requests=ports, **options)
    if key == "ambient":
        return AmbientModel(**options)
    if key == "assist":
        return AssistModel(**options)
    raise ValueError(f"no fake component named {key}")
