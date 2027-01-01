"""The kit's view of one component on the bus: Execute, properties and the signals it emits."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, ClassVar

from dbus_next import Message, MessageType, Variant
from dbus_next.aio import MessageBus
from dbus_next.introspection import Node

from . import spec
from .fakes.bridge import FakeBridge
from .fakes.screensaver import FakeScreenSaver
from .launch import Launcher, name_owner
from .registry import POLL, SIGNAL_WINDOW, ContractViolation, expect
from .spec import ComponentSpec

EXECUTE_TIMEOUT = 10.0
PROPERTIES = "org.freedesktop.DBus.Properties"
SILENT_TRIPS = 5  # round trips without a call to the bridge, after which the component has no more to ask


@dataclass(frozen=True)
class Reply:
    id: str
    ok: bool
    result: dict[str, Any] | None
    code: str | None
    message: str | None
    raw: str
    seconds: float


def parse_reply(text: str, seconds: float = 0.0) -> Reply:
    """A reply checked against the reply shape of section 1 (this is the closed-list check)."""
    try:
        body = json.loads(text)
    except ValueError:
        raise ContractViolation(f"the reply is not JSON: {text[:200]!r}") from None
    expect(isinstance(body, dict), f"the reply is not a JSON object: {text[:200]!r}")
    expect(isinstance(body.get("id"), str), f"the reply has no string id: {text[:200]!r}")
    expect(isinstance(body.get("ok"), bool), f"the reply has no boolean ok: {text[:200]!r}")
    if body["ok"]:
        expect(isinstance(body.get("result"), dict), f"an ok reply needs a result object: {text[:200]!r}")
        expect("error" not in body, f"an ok reply has no error: {text[:200]!r}")
        return Reply(body["id"], True, body["result"], None, None, text, seconds)
    error = body.get("error")
    expect(isinstance(error, dict), f"a failed reply needs an error object: {text[:200]!r}")
    expect("result" not in body, f"a failed reply has no result: {text[:200]!r}")
    expect(
        error.get("code") in spec.ERROR_CODES,
        f"error code {error.get('code')!r} is not in the closed list of section 1",
    )
    expect(isinstance(error.get("message"), str), f"the error has no text message: {text[:200]!r}")
    return Reply(body["id"], False, None, error["code"], error["message"], text, seconds)


@dataclass
class SignalLog:
    state_changed: list[float] = field(default_factory=list)
    properties: list[tuple[float, dict[str, Any], list[str]]] = field(default_factory=list)
    overlay_events: list[str] = field(default_factory=list)  # Glance's OverlayEvent (section 2)

    def clear(self) -> None:
        self.state_changed.clear()
        self.properties.clear()
        self.overlay_events.clear()

    def state_updates(self, interface: str) -> list[float]:
        """Times of PropertiesChanged signals naming State (changed or invalidated)."""
        return [
            t for t, changed, invalidated in self.properties if "State" in changed or "State" in invalidated
        ]


def _call_message(destination: str, path: str, interface: str, member: str, signature: str = "", body=()):
    return Message(
        destination=destination,
        path=path,
        interface=interface,
        member=member,
        signature=signature,
        body=list(body),
    )


class Target:
    """One component under test. Use `await Target(...).open()`."""

    def __init__(
        self,
        bus: MessageBus,
        component: ComponentSpec,
        *,
        bus_name: str | None = None,
        bridge: FakeBridge | None = None,
        screensaver: FakeScreenSaver | None = None,
        launcher: Launcher | None = None,
        trusted_origin: str | None = None,
        peers: Callable[[], Any] | None = None,
        reasons: Mapping[str, str] | None = None,
    ) -> None:
        self.bus = bus
        self.spec = component
        self.bus_name = bus_name or component.bus_name
        self.bridge = bridge
        self.screensaver = screensaver
        self.launcher = launcher
        self.trusted_origin = trusted_origin.rstrip("/") if trusted_origin else None
        self.peers = peers  # an async factory of extra connections to the same bus
        self.reasons = dict(reasons or {})
        self.signals = SignalLog()
        self.notes: list[str] = []
        self.owner: str | None = None
        self.left: set[str] = set()  # interruptions that a reset gave up waiting for

    @property
    def available(self) -> frozenset[str]:
        have = {
            "lock": self.screensaver is not None,
            "bridge": self.bridge is not None,
            "trusted_origin": self.trusted_origin is not None,
            "launch": self.launcher is not None,
            "peers": self.peers is not None,
        }
        return frozenset(need for need, present in have.items() if present)

    def why_missing(self, needs: list[str]) -> str:
        default = {
            "lock": "the kit could not own org.freedesktop.ScreenSaver on this bus",
            "bridge": "the kit could not own org.bigscreen.Bridge on this bus",
            "trusted_origin": "pass --trusted-origin with an origin the component trusts",
            "launch": "pass --launch so the kit starts the component itself",
            "peers": "the kit has no connection for fake peers",
        }
        return "; ".join(self.reasons.get(need, default[need]) for need in needs)

    def note(self, text: str) -> None:
        self.notes.append(text)

    # --- bus plumbing --------------------------------------------------------------------------

    async def open(self) -> Target:
        self.owner = await name_owner(self.bus, self.bus_name)
        expect(self.owner is not None, f"{self.bus_name} has no owner on the bus")
        await self.bus.call(
            _call_message(
                "org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus",
                "AddMatch",
                "s",
                [f"type='signal',path='{self.spec.path}'"],
            )
        )
        self.bus.add_message_handler(self._on_message)
        return self

    def close(self) -> None:
        self.bus.remove_message_handler(self._on_message)

    def _on_message(self, message: Message) -> None:
        if message.message_type != MessageType.SIGNAL or message.path != self.spec.path:
            return
        if message.sender != self.owner:
            return
        now = time.monotonic()
        if message.interface == self.spec.interface and message.member == "StateChanged":
            self.signals.state_changed.append(now)
        elif message.interface == self.spec.interface and message.member == "OverlayEvent":
            self.signals.overlay_events.append(str(message.body))
        elif message.interface == PROPERTIES and message.member == "PropertiesChanged":
            interface, changed, invalidated = message.body
            if interface == self.spec.interface:
                values = {k: v.value if isinstance(v, Variant) else v for k, v in changed.items()}
                self.signals.properties.append((now, values, list(invalidated)))

    async def dbus(self, interface: str, member: str, signature: str = "", body=(), path: str | None = None):
        return await self.bus.call(
            _call_message(self.bus_name, path or self.spec.path, interface, member, signature, body)
        )

    # --- Execute -------------------------------------------------------------------------------

    async def execute_raw(self, text: str, bus: MessageBus | None = None) -> tuple[str, float]:
        """Execute(text), from the kit's own connection or from `bus`."""
        started = time.monotonic()
        request = _call_message(self.bus_name, self.spec.path, self.spec.interface, "Execute", "s", [text])
        try:
            reply = await asyncio.wait_for((bus or self.bus).call(request), EXECUTE_TIMEOUT)
        except TimeoutError:
            raise ContractViolation(f"Execute gave no reply within {EXECUTE_TIMEOUT:g} s") from None
        seconds = time.monotonic() - started
        expect(
            reply.message_type == MessageType.METHOD_RETURN,
            f"Execute must answer with a reply, not the D-Bus error {reply.error_name}: {reply.body}",
        )
        expect(reply.signature == "s", f"Execute must return one string, not {reply.signature!r}")
        return reply.body[0], seconds

    async def send_text(self, text: str) -> Reply:
        raw, seconds = await self.execute_raw(text)
        return parse_reply(raw, seconds)

    async def send(self, request: Mapping[str, object]) -> Reply:
        """Send the request as given (no id is added)."""
        return await self.send_text(json.dumps(request, ensure_ascii=False))

    async def call(self, command: str, **arguments: object) -> Reply:
        """A request with a fresh id; the reply must echo it. To Glance it comes from a person."""
        return await self._call(self.bus, command, arguments)

    async def call_as_bridge(self, command: str, **arguments: object) -> Reply:
        """The same from the connection that owns the bridge's name, as an automation's request comes."""
        return await self._call(self.bridge.bus, command, arguments)  # type: ignore[union-attr]

    async def _call(self, bus: MessageBus, command: str, arguments: Mapping[str, object]) -> Reply:
        request_id = str(uuid.uuid4())
        request = {"id": request_id, "command": command, **arguments}
        reply = parse_reply(*await self.execute_raw(json.dumps(request, ensure_ascii=False), bus))
        expect(reply.id == request_id, f"the reply id {reply.id!r} is not the request id")
        return reply

    async def state(self) -> dict[str, Any]:
        reply = await self.call("get_state")
        expect(reply.ok, f"get_state never fails, but answered {reply.code}: {reply.message}")
        return reply.result  # type: ignore[return-value]

    async def prop(self, name: str) -> Any:
        reply = await self.dbus(PROPERTIES, "Get", "ss", [self.spec.interface, name])
        expect(
            reply.message_type == MessageType.METHOD_RETURN,
            f"reading the property {name} failed: {reply.error_name} {reply.body}",
        )
        return reply.body[0].value

    async def introspection(self) -> Node:
        reply = await self.dbus("org.freedesktop.DBus.Introspectable", "Introspect")
        expect(reply.message_type == MessageType.METHOD_RETURN, f"Introspect failed: {reply.body}")
        return Node.parse(reply.body[0])

    # --- waiting -------------------------------------------------------------------------------

    async def wait_for(self, probe: Callable[[], Any], timeout: float, message: str) -> Any:  # noqa: ASYNC109
        """Poll `probe` (sync or async) until it returns something true."""
        deadline = time.monotonic() + timeout
        while True:
            value = probe()
            if asyncio.iscoroutine(value):
                value = await value
            if value:
                return value
            if time.monotonic() >= deadline:
                raise ContractViolation(message)
            await asyncio.sleep(POLL)

    async def wait_state(self, *values: str, timeout: float = SIGNAL_WINDOW) -> str:  # noqa: ASYNC109
        """Wait until the State property is one of `values`."""
        last: list[str] = []

        async def probe() -> str | None:
            last[:] = [await self.prop("State")]
            return last[0] if last[0] in values else None

        try:
            return await self.wait_for(probe, timeout, "")
        except ContractViolation:
            raise ContractViolation(
                f"State did not become {' or '.join(values)} within {timeout:g} s (last seen: {last[0]})"
            ) from None

    async def lock(self, locked: bool) -> None:
        """Lock or unlock; a request sent after this reaches the component after the signal."""
        self.screensaver.set_active(locked)  # type: ignore[union-attr]
        # The signal leaves on the screen saver's connection, requests on the kit's, and D-Bus does not
        # order the two: once the bus has answered here, it has passed the signal on.
        bus = "org.freedesktop.DBus"
        await self.screensaver.bus.call(  # type: ignore[union-attr]
            _call_message(bus, "/org/freedesktop/DBus", bus, "GetId")
        )

    # --- between checks ------------------------------------------------------------------------

    RESET: ClassVar[dict[str, tuple[str, dict[str, Any]]]] = {
        "glance": ("dismiss", {"all": True}),
        "ambient": ("stop", {}),
        "assist": ("cancel", {}),
    }

    async def _bridge_left_alone(self, bridge: FakeBridge) -> None:
        """Wait until the component has stopped calling the bridge and holds nothing there.

        The quiet state does not say so: what was cancelled may still ask for the sound or give it back.
        The round trips are on the bridge's connection, so its answers are with the component before
        each, and what the component sent before answering is recorded after each. Whether it had to
        give the sound back is for the checks to say, so this ends after SIGNAL_WINDOW with a note.
        """
        deadline = time.monotonic() + SIGNAL_WINDOW
        seen, silent = len(bridge.calls) + len(bridge.lists), 0
        while silent < SILENT_TRIPS:
            await self.call_as_bridge("get_state")
            held = {i.id for i in bridge.interruptions.values() if i.owner == self.spec.key} - self.left
            calls = len(bridge.calls) + len(bridge.lists)
            if calls == seen and not bridge.answering and not held:
                silent += 1
                continue
            seen, silent = calls, 0
            if time.monotonic() >= deadline:
                self.left |= held
                what = f"{', '.join(sorted(held))} was not ended" if held else "the calls did not stop"
                self.note(f"the bridge before this check: {what} within {SIGNAL_WINDOW:g} s")
                return
            await asyncio.sleep(POLL)

    async def reset(self) -> None:
        """Unlock, end what is showing or running, wait for the quiet state, clear the log."""
        self.owner = await name_owner(self.bus, self.bus_name)
        expect(self.owner is not None, f"{self.bus_name} has no owner on the bus (did it crash?)")
        if self.bridge is not None:
            if not self.bridge.running:
                await self.bridge.start()
            self.bridge.on_begin = self.bridge.on_end = self.bridge.on_reply = None
            self.bridge.connected = True
        if self.screensaver is not None and self.screensaver.active:
            await self.lock(False)
            await asyncio.sleep(0.1)
        command, arguments = self.RESET[self.spec.key]
        reply = await self.call(command, **arguments)
        expect(reply.ok, f"{command} (to reset between checks) answered {reply.code}: {reply.message}")
        await self.wait_state(self.spec.quiet_state, timeout=5.0)
        if self.bridge is not None:
            await self._bridge_left_alone(self.bridge)
        await self.state()  # a round trip: signals sent before it have arrived
        self.signals.clear()
        if self.bridge is not None:
            self.bridge.calls.clear()
            self.bridge.requests.clear()
