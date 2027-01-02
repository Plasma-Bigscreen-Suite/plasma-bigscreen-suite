"""A recording stand-in for the bridge's local interfaces (contracts.md sections 5 and 6)."""

import functools
import itertools
import json
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from dbus_next import Message, MessageType
from dbus_next.aio import MessageBus
from dbus_next.errors import DBusError
from dbus_next.service import ServiceInterface, method

from .. import spec
from .service import BRIDGE, BRIDGE_PATH, BUSY, INVALID_ARGS, UNKNOWN_METHOD, own

OWNERS = {
    "glance": "org.bigscreen.Glance",
    "ambient": "org.bigscreen.Ambient",
    "assist": "org.bigscreen.Assist",
    "cast": "org.bigscreen.Cast",  # Couchloom Cast, section 14
}
INVALID_OWNER = f"{BRIDGE}.Error.InvalidOwner"  # not one of OWNERS
UNKNOWN_OWNER = f"{BRIDGE}.Error.UnknownOwner"  # its name is not on the bus
OPTIONS_LIMIT = 16384  # bytes
REASON_LIMIT = 128  # characters, counted before the bridge removes the control characters
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
MAX_INTERRUPTIONS = 64  # at a time, of all owners together


@dataclass
class Call:
    time: float
    member: str
    arguments: tuple[Any, ...]
    observed: Any = None
    options: dict[str, bool] | None = None  # None: the form without options was called
    id: str | None = None  # the interruption `Begin` or `Guard` started, or `End` named
    replied: float | None = None  # when it was answered; None while it runs and after an error


@dataclass
class Interruption:
    id: str
    owner: str
    reason: str
    kind: str  # "begin" or "guard"
    players: list[str] = field(default_factory=list)
    resume: bool | None = None  # what `Begin` said, for an ending that does not say
    released: dict[str, bool | None] | None = None  # only when it asked for the sound

    def listed(self) -> dict[str, Any]:
        row = {"id": self.id, "owner": self.owner, "reason": self.reason, "players": self.players}
        if self.resume is not None:
            row["resume"] = self.resume
        if self.released is not None:
            row |= {"release_audio": True, "released": self.released}
        return row


Hook = Callable[[Call], Awaitable[Any]]


def _counted(method: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[Any]]:
    """`answering` includes the call from its arrival to its answer, also to an error."""

    @functools.wraps(method)
    async def call(self: "FakeBridge", *arguments: Any) -> Any:
        self.answering += 1
        try:
            return await method(self, *arguments)
        finally:
            self.answering -= 1

    return call


def _options(text: str, known: set[str]) -> dict[str, bool]:
    try:
        options = json.loads(text) if len(text.encode()) <= OPTIONS_LIMIT else None
    except ValueError:
        options = None
    if (
        not isinstance(options, dict)
        or options.keys() - known
        or not all(isinstance(value, bool) for value in options.values())
    ):
        raise DBusError(INVALID_ARGS, f"the options are a JSON object of booleans: {sorted(known)}")
    return options


class _Interruptions(ServiceInterface):
    def __init__(self, bridge: "FakeBridge") -> None:
        super().__init__(f"{BRIDGE}.Interruptions")
        self.bridge = bridge

    # `Begin` and `End` exist with and without options; the signature of the call chooses.
    @method(name="Begin")
    async def BeginOptions(self, owner: "s", reason: "s", options: "s") -> "s":
        return json.dumps(await self.bridge._begin(owner, reason, options))

    @method(name="Begin")
    async def Begin_(self, owner: "s", reason: "s") -> "s":
        return (await self.bridge._open("Begin", owner, reason)).id

    @method()
    async def Guard(self, owner: "s", reason: "s") -> "s":
        return (await self.bridge._open("Guard", owner, reason)).id

    @method(name="End")
    async def EndOptions(self, interruption: "s", options: "s"):
        self.bridge._need_options()
        await self.bridge._end(interruption, _options(options, {"resume"}))

    @method(name="End")
    async def End_(self, interruption: "s"):
        await self.bridge._end(interruption)

    @method()
    def List(self) -> "s":
        self.bridge.lists.append(time.monotonic())
        return json.dumps([i.listed() for i in self.bridge.interruptions.values()])


class _Requests(ServiceInterface):
    def __init__(self, bridge: "FakeBridge") -> None:
        super().__init__(f"{BRIDGE}.Requests")
        self.bridge = bridge

    @method()
    def Glance(self, request: "s") -> "s":
        return self.bridge._glance_request(request)


def _envelope(request_id: str, code: str | None = None, message: str = "") -> str:
    if code is None:
        return json.dumps({"id": request_id, "ok": True, "result": {"delivered": True}})
    return json.dumps({"id": request_id, "ok": False, "error": {"code": code, "message": message}})


def _allowed(request: dict[str, Any]) -> bool:
    """Section 6: the ref of a card, or camera content without `url` or `sources`."""
    command, arguments = request.get("command"), request.get("arguments")
    if command == "select":
        return spec.object_problem(spec.SELECT_ARGS, arguments) is None
    if command not in ("show", "open") or not isinstance(arguments, dict):
        return False
    if command == "show":
        content = arguments.get("content")
        target = content if isinstance(content, dict) and content.get("type") == "camera" else None
    else:
        params = arguments.get("params", {})
        target = params if arguments.get("experience") == "camera" and isinstance(params, dict) else None
    return target is not None and "url" not in target and "sources" not in target


class FakeBridge:
    """Owns `org.bigscreen.Bridge` and records every call it gets, with its `time.monotonic()`.

    `on_begin` and `on_end` run inside the call, before it answers, so a check can read the
    component's `State` at that moment; what they return is stored as the call's `observed`.
    `on_reply` runs once the interruption exists and is listed: held long enough, the owner never
    learns the id. `lists` has the time of every `List`.
    `connected` is whether a Home Assistant client is connected (it decides `Requests.Glance`), and
    `card_select` whether Glance's features list that name (the real bridge reads its state).

    It has no WebSocket either: `forward_card` is what the bridge decides about the card of a
    `glance_show`, and `forwarded` lists the cards that would reach Glance.

    It has no players, so it does not decide whose pause it was (section 5). What a component owes that
    rule is to map nothing before the answer, whose time is a call's `replied`. `sound` is what `Begin`
    answers as `players` when asked for the sound, and `ended` lists each interruption that ended with
    the `resume` that applied: what `End` said, else what `Begin` said, else None. `begin_options` are
    the options `Begin` knows: without `resume` it acts as an older bridge, and None is a bridge without
    the forms with options. With `limit` interruptions running, `Begin` and `Guard` answer `Busy`.
    """

    def __init__(self, bus: MessageBus) -> None:
        self.bus = bus
        self.calls: list[Call] = []
        self.answering = 0  # the `Begin`, `Guard` and `End` calls that run now
        self.interruptions: dict[str, Interruption] = {}
        self.ended: list[tuple[str, bool | None]] = []
        self.sound: list[dict[str, Any]] = []
        self.begin_options: set[str] | None = {"release_audio", "resume"}
        self.limit = MAX_INTERRUPTIONS
        self.requests: list[dict[str, Any]] = []
        self.forwarded: list[dict[str, Any]] = []
        self.on_begin: Hook | None = None
        self.on_reply: Hook | None = None
        self.lists: list[float] = []
        self.on_end: Hook | None = None
        self.connected = True
        self.card_select = True
        self._ids = itertools.count(1)
        self._interfaces = (_Interruptions(self), _Requests(self))
        self.running = False

    async def start(self) -> "FakeBridge":
        for interface in self._interfaces:
            self.bus.export(BRIDGE_PATH, interface)
        try:
            await own(self.bus, BRIDGE)
        except Exception:
            self.bus.unexport(BRIDGE_PATH)
            raise
        self.bus.add_message_handler(self._owner_changes)
        await self.bus.call(
            Message(
                destination="org.freedesktop.DBus",
                path="/org/freedesktop/DBus",
                interface="org.freedesktop.DBus",
                member="AddMatch",
                signature="s",
                body=["type='signal',sender='org.freedesktop.DBus',member='NameOwnerChanged'"],
            )
        )
        self.running = True
        return self

    async def stop(self) -> None:
        """Leave the bus (the component then sees no bridge); `start()` comes back."""
        self.bus.remove_message_handler(self._owner_changes)
        await self.bus.release_name(BRIDGE)
        self.bus.unexport(BRIDGE_PATH)
        self.running = False

    def record(self, member: str, *arguments: Any) -> Call:
        entry = Call(time.monotonic(), member, arguments)
        self.calls.append(entry)
        return entry

    async def _has_owner(self, name: str) -> bool:
        reply = await self.bus.call(
            Message(
                destination="org.freedesktop.DBus",
                path="/org/freedesktop/DBus",
                interface="org.freedesktop.DBus",
                member="NameHasOwner",
                signature="s",
                body=[name],
            )
        )
        return reply.message_type != MessageType.ERROR and bool(reply.body[0])

    def _need_options(self) -> set[str]:
        if self.begin_options is None:
            raise DBusError(UNKNOWN_METHOD, "this bridge has no options")
        return self.begin_options

    async def _begin(self, owner: str, reason: str, text: str) -> dict[str, Any]:
        options = _options(text, self._need_options())
        interruption = await self._open("Begin", owner, reason, options)
        interruption.resume = options.get("resume")
        if not options.get("release_audio"):
            return {"interruption_id": interruption.id}
        interruption.released = {row["player"]: row["released"] for row in self.sound}
        return {"interruption_id": interruption.id, "players": self.sound}

    @_counted
    async def _open(
        self, member: str, owner: str, reason: str, options: dict[str, bool] | None = None
    ) -> Interruption:
        entry = self.record(member, owner, reason)
        entry.options = options
        name = OWNERS.get(owner)
        if name is None:
            raise DBusError(INVALID_OWNER, f"the owner is one of {', '.join(OWNERS)}")
        if not await self._has_owner(name):
            raise DBusError(UNKNOWN_OWNER, f"{owner} is not on the bus")
        if len(reason) > REASON_LIMIT:
            raise DBusError(INVALID_ARGS, f"the reason has at most {REASON_LIMIT} characters")
        if len(self.interruptions) >= self.limit:
            raise DBusError(BUSY, f"{self.limit} interruptions are running")
        if self.on_begin is not None:
            entry.observed = await self.on_begin(entry)
        interruption = Interruption(f"fake-{next(self._ids)}", owner, CONTROL.sub("", reason), member.lower())
        self.interruptions[interruption.id] = interruption
        entry.id = interruption.id
        if self.on_reply is not None:
            await self.on_reply(entry)
        entry.replied = time.monotonic()
        return interruption

    @_counted
    async def _end(self, interruption: str, options: dict[str, bool] | None = None) -> None:
        entry = self.record("End", interruption)
        entry.options, entry.id = options, interruption
        if self.on_end is not None:
            entry.observed = await self.on_end(entry)
        self._remove(interruption, (options or {}).get("resume"))
        entry.replied = time.monotonic()

    def _remove(self, interruption: str, resume: bool | None = None) -> None:
        held = self.interruptions.pop(interruption, None)
        if held is not None:
            self.ended.append((held.id, held.resume if resume is None else resume))

    def _owner_changes(self, message: Message) -> None:
        if message.message_type != MessageType.SIGNAL or message.member != "NameOwnerChanged":
            return
        name, _, new_owner = message.body
        for key, well_known in OWNERS.items():
            if name == well_known and not new_owner:
                for interruption in [i for i in self.interruptions.values() if i.owner == key]:
                    self.record("End", interruption.id).observed = "owner left the bus"
                    self._remove(interruption.id)

    def forward_card(self, content: dict[str, Any], glance: dict[str, Any]) -> str | None:
        """Section 6 "Cards": the error code for a card, or None when it goes to a Glance whose
        `get_state` is `glance`."""
        offered = [name for name in spec.CARD_LAYOUTS if name in (glance.get("card_layouts") or ())]
        listed = (
            spec.CARDS in (glance.get("features") or ()) and glance.get("card_schema") == spec.CARD_SCHEMA
        )
        if not spec.card_unsupported(content, ()):  # not even with nothing offered: a malformed name
            return "invalid_request"
        if not listed or spec.card_unsupported(content, offered):
            return "unsupported"
        if spec.card_problem(content):
            return "invalid_request"
        self.forwarded.append(content)
        return None

    def _glance_request(self, text: str) -> str:
        try:
            request = json.loads(text)
        except ValueError:
            request = None
        if not isinstance(request, dict) or not isinstance(request.get("request_id"), str):
            self.record("Glance", text)
            return _envelope("", "invalid_request", "not a request")
        self.record("Glance", request)
        request_id = request["request_id"]
        if request.get("command") == "select" and not self.card_select:
            return _envelope(request_id, "unsupported", "this Glance does not offer selections")
        if not _allowed(request):
            return _envelope(request_id, "invalid_request", "only a card's ref or a camera without sources")
        if not self.connected:
            return _envelope(request_id, "unavailable", "no Home Assistant client is connected")
        self.requests.append(request)
        return _envelope(request_id)
