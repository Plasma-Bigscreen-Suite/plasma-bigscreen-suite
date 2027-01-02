"""Serve a fake component model on D-Bus: the contract interface, the lock and the bridge ports.

Besides the contract interface at the component's object path, every fake serves
`org.bigscreen.Testing` at `/org/bigscreen/Testing` so tests in any language can drive it. That
interface is not part of the contract and no real component has it.
"""

import asyncio
import contextlib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from dbus_next import BusType, Message, MessageType
from dbus_next.aio import MessageBus
from dbus_next.constants import NameFlag, PropertyAccess, RequestNameReply
from dbus_next.errors import DBusError
from dbus_next.service import ServiceInterface, dbus_property, method, signal

from .. import spec
from ..launch import name_owner
from .assist_input import RemoteInput
from .input_service import InputInterface
from .model import FROM_PERSON, ComponentModel

TESTING_NAME = "org.bigscreen.Testing"
TESTING_PATH = "/org/bigscreen/Testing"
SCREENSAVER = "org.freedesktop.ScreenSaver"
BRIDGE = "org.bigscreen.Bridge"
BRIDGE_PATH = "/org/bigscreen/Bridge"
# Section 5: callers of Begin and Guard time out no sooner than 1.5 seconds, and of Begin with
# options no sooner than 4.
BRIDGE_TIMEOUT = 2.0
TAKE_TIMEOUT = 4.5
END_TIMEOUT = 5.0
UNKNOWN_METHOD = "org.freedesktop.DBus.Error.UnknownMethod"
INVALID_ARGS = "org.freedesktop.DBus.Error.InvalidArgs"
BUSY = f"{BRIDGE}.Error.Busy"  # no room for another interruption
TIMED_OUT = "timed out"  # instead of the name of an error
STARTED_NOTHING = (UNKNOWN_METHOD, INVALID_ARGS, BUSY)  # any other error leaves that open
TICK = 0.05


class NameTaken(RuntimeError):
    """The bus name already has an owner; a fake never replaces or queues behind it."""


async def own(bus: MessageBus, name: str) -> None:
    reply = await bus.request_name(name, NameFlag.DO_NOT_QUEUE)
    if reply not in (RequestNameReply.PRIMARY_OWNER, RequestNameReply.ALREADY_OWNER):
        raise NameTaken(f"{name} already has an owner")


async def answer(bus: MessageBus, message: Message, timeout: float = BRIDGE_TIMEOUT) -> Message | None:  # noqa: ASYNC109
    """The reply to a method call, also an error; None without an answer in time."""
    try:
        return await asyncio.wait_for(bus.call(message), timeout)
    except TimeoutError:
        return None


async def call(bus: MessageBus, message: Message, timeout: float = BRIDGE_TIMEOUT) -> Message | None:  # noqa: ASYNC109
    """A method call; None for an error, a missing peer or no answer in time."""
    reply = await answer(bus, message, timeout)
    return None if reply is None or reply.message_type == MessageType.ERROR else reply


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
    async def Select(self, ref: "s") -> "b":
        try:
            return await self.model.select(ref)
        except ValueError as error:
            raise DBusError(f"{TESTING_NAME}.Error.InvalidArgs", str(error)) from None

    @method()
    def Journal(self) -> "s":
        return json.dumps(self.model.journal)

    @method()
    async def Reset(self):
        self.model.reset()
        await self.model.settle()


@dataclass(eq=False)
class Late:
    """A `Begin` without a clear answer, while what asked for it is still active."""

    owner: str
    adopt: Callable[[str], bool]


def _started(reply: Message, options: dict[str, bool] | None) -> tuple[str | None, str]:
    """The id a reply to `Begin` names, or None, and what it says about the sound output."""
    try:
        answered = {"interruption_id": reply.body[0]} if options is None else json.loads(reply.body[0])
        interruption = answered["interruption_id"]
    except (ValueError, TypeError, KeyError):
        return None, "unknown"
    if "players" not in answered:
        return interruption, "unknown"
    released = [row["released"] for row in answered["players"]]
    return interruption, "busy" if False in released else "unknown" if None in released else "free"


class BridgePorts:
    """A component's view of the bridge (sections 5 and 6) over the bus."""

    def __init__(self, bus: MessageBus) -> None:
        self.bus = bus
        self.output = "unknown"  # what the last Begin said about the sound output
        self.held: set[str] = set()  # the interruptions this component knows it has
        self.unanswered = 0  # its own Begin and Guard calls that wait for the bridge
        self.late: list[Late] = []
        self.ended: set[str] = set()  # an `End` was sent for these; none is sent again
        self.bridge: str | None = None  # the bus connection that gave the ids
        self.tasks: set[asyncio.Task] = set()
        self.owed: str | None = None  # the owner whose reconciling could not be done yet

    @staticmethod
    def _message(interface: str, member: str, *body: str) -> Message:
        return Message(
            destination=BRIDGE,
            path=BRIDGE_PATH,
            interface=f"{BRIDGE}.{interface}",
            member=member,
            signature="s" * len(body),
            body=list(body),
        )

    async def _call(self, interface: str, member: str, *body: str) -> Any:
        reply = await call(self.bus, self._message(interface, member, *body))
        self._seen(reply)
        return reply.body[0] if reply is not None and reply.body else None

    def _seen(self, reply: Message | None) -> None:
        """Another bridge forgot every interruption, and its ids are new ones."""
        if reply is not None and reply.sender != self.bridge:
            self.bridge = reply.sender
            self.ended.clear()

    async def _begin(
        self,
        owner: str,
        reason: str,
        options: dict[str, bool] | None,
        adopt: Callable[[str], bool] = lambda _late: False,
    ) -> tuple[str | None, str]:
        """The id or None, and the name of the D-Bus error, `TIMED_OUT` or `""`."""
        self.output = "unknown"
        body = [owner, reason] if options is None else [owner, reason, json.dumps(options)]
        timeout = BRIDGE_TIMEOUT if options is None else TAKE_TIMEOUT
        begin = asyncio.ensure_future(self.bus.call(self._message("Interruptions", "Begin", *body)))
        self.unanswered += 1
        try:
            await asyncio.wait({begin}, timeout=timeout)
        finally:
            self.unanswered -= 1
        late = Late(owner, adopt)
        if not begin.done():
            self.late.append(late)
            self._keep(asyncio.ensure_future(self._answered_late(late, begin, options)))
            return None, TIMED_OUT
        reply = begin.result()
        if reply.message_type == MessageType.ERROR:
            if reply.error_name not in STARTED_NOTHING:
                self.late.append(late)
            return None, reply.error_name
        self._seen(reply)
        interruption, self.output = _started(reply, options)
        if interruption is None:
            self.late.append(late)
        else:
            self.held.add(interruption)
        return interruption, ""

    def _keep(self, task: asyncio.Task) -> None:
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)

    async def _answered_late(
        self, late: Late, begin: asyncio.Future[Message], options: dict[str, bool] | None
    ) -> None:
        """Section 5, "A `Begin` that timed out": adopt the id, or end it at once."""
        reply = await begin
        if reply.message_type == MessageType.ERROR:  # still unknown whether it started anything
            return
        self._seen(reply)
        interruption, output = _started(reply, options)
        if interruption is None:
            return
        if late in self.late:
            self.late.remove(late)
            if late.adopt(interruption):
                self.held.add(interruption)
                self.output = output
                return
        await self._end(interruption)

    async def released(self) -> None:
        """What asked has ended: a take of it without a clear answer is settled with `List`, and a
        reconciling that could not be done is tried again."""
        owner = self.late[0].owner if self.late else self.owed
        self.late.clear()
        if owner is not None:
            await self.reconcile(owner)

    async def begin(self, owner: str, reason: str, options: dict[str, bool] | None = None) -> str | None:
        """One `Begin`, plain or with `options`, without any fallback."""
        return (await self._begin(owner, reason, options))[0]

    async def take(
        self,
        owner: str,
        reason: str,
        wanted: Callable[[], bool] = lambda: True,
        adopt: Callable[[str], bool] = lambda _late: False,
    ) -> str | None:
        """Section 5, "Taking the sound": the newest `Begin`, and the older forms by their error."""
        asked = {"release_audio": True, "resume": True}
        interruption, error = await self._begin(owner, reason, asked, adopt)
        if error in (INVALID_ARGS, UNKNOWN_METHOD) and not wanted():
            return None
        if error == INVALID_ARGS:
            interruption, error = await self._begin(owner, reason, {"release_audio": True}, adopt)
        elif error == UNKNOWN_METHOD:
            interruption, error = await self._begin(owner, reason, None, adopt)
        return interruption

    async def reconcile(self, owner: str) -> bool:
        """End what the bridge holds for `owner` and this component does not know. False when that
        is not possible now: `released` tries again, never a take or a guard, because the film could
        then resume under what is on screen."""
        self.owed = owner
        waits = self.unanswered or self.late
        text = None if waits else await self._call("Interruptions", "List")
        if text is None or self.unanswered or self.late:
            return False
        try:
            rows = json.loads(text)
        except ValueError:
            return False
        self.owed = None
        for row in rows:
            if row["owner"] == owner and row["id"] not in self.held:
                await self._end(row["id"])
        return True

    async def guard(self, owner: str, reason: str) -> str | None:
        self.unanswered += 1
        try:
            interruption = await self._call("Interruptions", "Guard", owner, reason)
        finally:
            self.unanswered -= 1
        if interruption is not None:
            self.held.add(interruption)
        return interruption

    async def end(self, interruption: str) -> None:
        await self._end(interruption)
        self.held.discard(interruption)

    async def _end(self, interruption: str) -> None:
        if interruption not in self.ended:
            self.ended.add(interruption)
            await call(self.bus, self._message("Interruptions", "End", interruption), END_TIMEOUT)

    async def glance(self, request: dict[str, Any]) -> dict[str, Any] | None:
        text = await self._call("Requests", "Glance", json.dumps(request))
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
    if model.interruptions is not None and bus_name == model.spec.bus_name:
        await model.interruptions.reconcile(model.spec.key)
    served = Served(bus, model, bus_name, interface)
    served.remote_input = remote_input
    loop = asyncio.get_running_loop()
    bridge: list[str] = [""]  # the connection that owns the bridge's name

    def on_message(message: Message) -> None:
        if message.message_type == MessageType.METHOD_CALL and message.member == "Execute":
            FROM_PERSON.set(message.sender != bridge[0])  # the task that carries it out copies this
        if message.message_type != MessageType.SIGNAL:
            return
        if message.member == "NameOwnerChanged" and message.body[0] == BRIDGE:
            bridge[0] = message.body[2]
        if message.interface == SCREENSAVER and message.member == "ActiveChanged":
            model.set_locked(bool(message.body[0]))
        elif message.member == "NameOwnerChanged" and message.body[0] == SCREENSAVER and message.body[2]:
            served.tasks.append(loop.create_task(_read_lock(bus, model)))

    served.handler = on_message
    bus.add_message_handler(on_message)
    for rule in (
        f"type='signal',interface='{SCREENSAVER}',member='ActiveChanged'",
        f"type='signal',sender='org.freedesktop.DBus',member='NameOwnerChanged',arg0='{SCREENSAVER}'",
        f"type='signal',sender='org.freedesktop.DBus',member='NameOwnerChanged',arg0='{BRIDGE}'",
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
    bridge[0] = await name_owner(bus, BRIDGE) or bridge[0]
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
    """The fake model for a component key, wired to the bridge on `bus`."""
    from .ambient import AmbientModel
    from .assist import AssistModel
    from .glance import GlanceModel

    ports = BridgePorts(bus)
    if key == "glance":
        return GlanceModel(trusted_origins=trusted_origins, interruptions=ports, requests=ports, **options)
    if key == "ambient":
        return AmbientModel(interruptions=ports, **options)
    if key == "assist":
        return AssistModel(interruptions=ports, **options)
    raise ValueError(f"no fake component named {key}")
