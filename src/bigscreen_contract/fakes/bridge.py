"""A recording stand-in for the bridge's local interfaces (contracts.md sections 5 and 6)."""

import itertools
import json
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from dbus_next import Message, MessageType
from dbus_next.aio import MessageBus
from dbus_next.errors import DBusError
from dbus_next.service import ServiceInterface, method

from .service import BRIDGE, BRIDGE_PATH, own

OWNERS = {
    "glance": "org.bigscreen.Glance",
    "ambient": "org.bigscreen.Ambient",
    "assist": "org.bigscreen.Assist",
    "cast": "org.bigscreen.Cast",  # Couchloom Cast, section 14
}
UNKNOWN_OWNER = f"{BRIDGE}.Error.UnknownOwner"


@dataclass
class Call:
    time: float
    member: str
    arguments: tuple[Any, ...]
    observed: Any = None


@dataclass
class Interruption:
    id: str
    owner: str
    reason: str
    kind: str  # "begin" or "guard"
    players: list[str] = field(default_factory=list)


Hook = Callable[[Call], Awaitable[Any]]


class _Interruptions(ServiceInterface):
    def __init__(self, bridge: "FakeBridge") -> None:
        super().__init__(f"{BRIDGE}.Interruptions")
        self.bridge = bridge

    @method()
    async def Begin(self, owner: "s", reason: "s") -> "s":
        return await self.bridge._open("Begin", owner, reason)

    @method()
    async def Guard(self, owner: "s", reason: "s") -> "s":
        return await self.bridge._open("Guard", owner, reason)

    @method()
    async def End(self, interruption: "s"):
        await self.bridge._end(interruption)

    @method()
    def List(self) -> "s":
        return json.dumps(
            [
                {"id": i.id, "owner": i.owner, "reason": i.reason, "players": i.players}
                for i in self.bridge.interruptions.values()
            ]
        )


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


def _camera_only(request: dict[str, Any]) -> bool:
    """Section 6: only camera content without `url` or `sources` can be requested."""
    arguments = request.get("arguments")
    if not isinstance(arguments, dict):
        return False
    if request.get("command") == "show":
        content = arguments.get("content")
        target = content if isinstance(content, dict) and content.get("type") == "camera" else None
    else:
        params = arguments.get("params", {})
        target = params if arguments.get("experience") == "camera" and isinstance(params, dict) else None
    return target is not None and "url" not in target and "sources" not in target


class FakeBridge:
    """Owns `org.bigscreen.Bridge` and records every call it gets.

    `on_begin` and `on_end` run inside the call, before it answers, so a check can read the
    component's `State` at that moment; what they return is stored as the call's `observed`.
    `connected` is whether a Home Assistant client is connected (it decides `Requests.Glance`).
    """

    def __init__(self, bus: MessageBus) -> None:
        self.bus = bus
        self.calls: list[Call] = []
        self.interruptions: dict[str, Interruption] = {}
        self.requests: list[dict[str, Any]] = []
        self.on_begin: Hook | None = None
        self.on_end: Hook | None = None
        self.connected = True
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

    async def _open(self, member: str, owner: str, reason: str) -> str:
        entry = self.record(member, owner, reason)
        name = OWNERS.get(owner)
        if name is None or not await self._has_owner(name):
            raise DBusError(UNKNOWN_OWNER, f"{owner} is not on the bus")
        if self.on_begin is not None:
            entry.observed = await self.on_begin(entry)
        interruption = Interruption(f"fake-{next(self._ids)}", owner, reason, member.lower())
        self.interruptions[interruption.id] = interruption
        return interruption.id

    async def _end(self, interruption: str) -> None:
        entry = self.record("End", interruption)
        if self.on_end is not None:
            entry.observed = await self.on_end(entry)
        self.interruptions.pop(interruption, None)

    def _owner_changes(self, message: Message) -> None:
        if message.message_type != MessageType.SIGNAL or message.member != "NameOwnerChanged":
            return
        name, _, new_owner = message.body
        for key, well_known in OWNERS.items():
            if name == well_known and not new_owner:
                for interruption in [i for i in self.interruptions.values() if i.owner == key]:
                    self.record("End", interruption.id).observed = "owner left the bus"
                    del self.interruptions[interruption.id]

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
        if request.get("command") not in ("show", "open") or not _camera_only(request):
            return _envelope(request_id, "invalid_request", "only camera content without sources")
        if not self.connected:
            return _envelope(request_id, "unavailable", "no Home Assistant client is connected")
        self.requests.append(request)
        return _envelope(request_id)
