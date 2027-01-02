"""Assist: section 4, "Input from Couchloom Cast". Skipped for an Assist without `remote_input`."""

from __future__ import annotations

import asyncio
import contextlib
import json
import socket
import time
from collections.abc import AsyncIterator
from typing import Any

from dbus_next import Message, MessageType, RequestNameReply
from dbus_next.aio import MessageBus
from dbus_next.constants import NameFlag

from .. import assist_input as contract
from ..client import EXECUTE_TIMEOUT, Reply, Target, parse_reply
from ..registry import EXPIRY_WINDOW, QUIET_WINDOW, ContractViolation, Skipped, check, expect
from .common import expect_code, expect_ok, fresh_id, quiet
from .takeover import openings, prepare

ANSWER_WINDOW = 15.0  # a typed request is answered, or fails with an error
SPEECH_WINDOW = 30.0  # the answer has been spoken, or shown for as long as it takes to read
SPOKEN = 30  # sound frames of 20 ms: longer than a brush of the button

HOLD = {
    "input": "audio",
    "mode": "hold",
    "destination": "tv",
    "conversation_id": None,
    "label": "Contract phone",
}
TEXT = {
    "input": "text",
    "text": "what time is it",
    "destination": "silent",
    "conversation_id": None,
    "label": "Contract phone",
}


class Stream:
    """One `Open` and Cast's end of its stream."""

    def __init__(self, reply: Reply, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.reply = reply
        self.reader = reader
        self.writer = writer
        self.heard = 0.0  # when the last object came
        self._frames = contract.Frames()
        self._waiting: list[tuple[int, Any]] = []

    def send(self, value: dict[str, Any]) -> None:
        self.writer.write(contract.json_frame(value))

    async def next(self) -> dict[str, Any] | None:
        """The next object, checked against the contract; None when Assist closed its end."""
        while not self._waiting:
            data = b""
            with contextlib.suppress(ConnectionError):
                data = await self.reader.read(4096)
            if not data:
                return None
            try:
                self._waiting += self._frames.feed(data)
            except contract.BadFrame as error:
                raise ContractViolation(f"Assist sent {error}") from None
        kind, value = self._waiting.pop(0)
        self.heard = time.monotonic()
        expect(kind == contract.JSON, "Assist sends only JSON frames")
        problem = contract.event_problem(value)
        expect(problem is None, f"Assist sent an object that breaks the contract: {problem}")
        return value

    async def last(self, timeout: float = EXPIRY_WINDOW) -> dict[str, Any]:  # noqa: ASYNC109
        """The one object that ends the turn; after it the stream must be closed."""
        try:
            async with asyncio.timeout(timeout):
                while (value := await self.next()) is not None:
                    if value["type"] in contract.LAST:
                        after = await self.next()
                        expect(after is None, f"after {value['type']} nothing may follow, got {after}")
                        return value
        except TimeoutError:
            raise ContractViolation(f"the turn did not end and close its stream in {timeout:g} s") from None
        raise ContractViolation("Assist closed the stream without result, cancelled or error")

    async def closed(self) -> bool:
        """Assist closed its end and sent nothing."""
        try:
            async with asyncio.timeout(EXPIRY_WINDOW):
                return await self.next() is None
        except TimeoutError:
            return False


async def open_turn(target: Target, bus: MessageBus, request: dict[str, Any] | str) -> Stream:
    """Call `Open` from `bus`; a dict gets a fresh id, which the reply must echo."""
    ours, theirs = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    request_id = fresh_id()
    text = request if isinstance(request, str) else json.dumps({"id": request_id, **request})
    message = Message(
        destination=target.bus_name,
        path=target.spec.path,
        interface=contract.INTERFACE,
        member="Open",
        signature="sh",
        body=[text, 0],
        unix_fds=[theirs.fileno()],
    )
    try:
        answer = await asyncio.wait_for(bus.call(message), EXECUTE_TIMEOUT)
    except TimeoutError:
        ours.close()
        raise ContractViolation(f"Open gave no reply within {EXECUTE_TIMEOUT:g} s") from None
    finally:
        theirs.close()  # Assist has its own copy
    reader, writer = await asyncio.open_connection(sock=ours)
    if answer.message_type != MessageType.METHOD_RETURN or answer.signature != "s":
        writer.close()
        raise ContractViolation(f"Open must answer with one string, got {answer.error_name}: {answer.body}")
    reply = parse_reply(answer.body[0])
    if not isinstance(request, str):
        expect(reply.id == request_id, f"the reply id {reply.id!r} is not the request id")
    return Stream(reply, reader, writer)


async def remote_input(target: Target) -> dict[str, Any]:
    value = (await target.state()).get("remote_input")
    if value is None:
        raise Skipped("this Assist takes no input from Couchloom Cast (no remote_input in get_state)")
    return value


@contextlib.asynccontextmanager
async def caster(target: Target, connected: bool = True) -> AsyncIterator[MessageBus]:
    """A connection that owns org.bigscreen.Cast, or Skipped when no turn could be tried."""
    await remote_input(target)

    async def ready() -> bool:
        return (await target.state())["ready"]

    if connected:
        with contextlib.suppress(ContractViolation):  # the first check may come while Assist starts
            await target.wait_for(ready, EXPIRY_WINDOW, "")
        state = await remote_input(target)
        if not (state["audio"] and state["text"]):
            raise Skipped("Assist has no Home Assistant here, so no turn could start")
    bus = await target.peers()  # type: ignore[misc]
    try:
        if await bus.request_name(contract.CALLER, NameFlag.DO_NOT_QUEUE) != RequestNameReply.PRIMARY_OWNER:
            raise Skipped(f"{contract.CALLER} already has an owner on this bus")
        yield bus
    finally:
        bus.disconnect()


async def started(target: Target, bus: MessageBus, request: dict[str, Any]) -> Stream:
    stream = await open_turn(target, bus, request)
    result = expect_ok(stream.reply, "Open")
    state = "listening" if request["input"] == "audio" else "processing"
    expect(result == {"state": state}, f"Open must answer {{state: {state}}}, got {result}")
    return stream


async def busy(target: Target, expected: bool, when: str) -> None:
    async def probe() -> bool:
        return (await remote_input(target))["busy"] is expected

    word = "true" if expected else "false"
    await target.wait_for(probe, EXPIRY_WINDOW, f"remote_input.busy must be {word} {when}")


def expect_cancelled(value: dict[str, Any], reason: str, what: str) -> None:
    expect(
        value == {"type": "cancelled", "reason": reason},
        f"{what}: the turn must end with cancelled, {reason}, got {value}",
    )


@check("s4.input.state", "4", components=["assist"])
async def input_state(target: Target) -> None:
    """remote_input has its keys, and Origin is empty while nothing is on screen."""
    problem = contract.remote_input_problem(await remote_input(target))
    expect(problem is None, f"get_state.remote_input {problem}")
    expect(await target.prop("Origin") == "", "Origin must be empty while nothing is on screen")


@check("s4.input.interface", "4", components=["assist"])
async def input_interface(target: Target) -> None:
    """org.bigscreen.Assist.Input has Open(s, h) -> s, and Origin is a read-only string."""
    await remote_input(target)
    interfaces = {i.name: i for i in (await target.introspection()).interfaces}
    expect(contract.INTERFACE in interfaces, f"no interface {contract.INTERFACE}")
    methods = {m.name: m for m in interfaces[contract.INTERFACE].methods}
    expect("Open" in methods, "no Open method")
    given = [a.signature for a in methods["Open"].in_args], [a.signature for a in methods["Open"].out_args]
    expect(given == (["s", "h"], ["s"]), f"Open must be (s, h) -> s, got {given}")
    origin = {p.name: p for p in interfaces[target.spec.interface].properties}.get("Origin")
    expect(origin is not None, "no property Origin")
    expect(
        origin.signature == "s" and origin.access.value == "read",  # type: ignore[union-attr]
        "Origin must be a read-only string",
    )


@check("s4.input.caller", "4", components=["assist"], needs=["peers"])
async def input_caller(target: Target) -> None:
    """Open from a connection that does not own org.bigscreen.Cast is untrusted and starts nothing."""
    await remote_input(target)
    bus = await target.peers()  # type: ignore[misc]
    try:
        stream = await open_turn(target, bus, HOLD)
        expect_code(stream.reply, "untrusted", "Open from another program")
        expect(await stream.closed(), "after a refusal Assist must close its end")
        stream.writer.close()
    finally:
        bus.disconnect()
    expect(await target.prop("State") == target.spec.quiet_state, "a refused Open changed State")


def _refused_requests() -> list[tuple[str, dict[str, Any]]]:
    out: list[tuple[str, dict[str, Any]]] = [
        ("no input", {k: v for k, v in HOLD.items() if k != "input"}),
        ("an unknown input", {**HOLD, "input": "zz"}),
        ("an unknown key", {**HOLD, "zz_unknown": 1}),
        ("no mode", {k: v for k, v in HOLD.items() if k != "mode"}),
        ("an unknown mode", {**HOLD, "mode": "zz"}),
        ("text with audio", {**HOLD, "text": "x"}),
        ("a mode with text", {**TEXT, "mode": "hold"}),
        ("no text", {k: v for k, v in TEXT.items() if k != "text"}),
    ]
    for key, base, bad in (
        ("text", TEXT, ("", "  ", "a" * 501, "a\x07b", "a\nb", 1, None)),
        ("label", HOLD, ("", "a" * 41, "a\x07b", 1, None)),
        ("conversation_id", HOLD, ("a" * 129, 1, [])),
    ):
        out += [(f"{key}={json.dumps(value)[:20]}", {**base, key: value}) for value in bad]
    return out


@check("s4.input.rules", "4", components=["assist"], needs=["peers"])
async def input_rules(target: Target) -> None:
    """Every request outside the table is invalid_request; values at the bounds are accepted."""
    async with caster(target, connected=False) as bus:
        for label, request in _refused_requests():
            stream = await open_turn(target, bus, request)
            expect_code(stream.reply, "invalid_request", f"Open with {label}")
            expect(await stream.closed(), f"after refusing {label} Assist must close its end")
            stream.writer.close()
        stream = await open_turn(target, bus, "not json")
        expect_code(stream.reply, "invalid_request", "Open with a request that is not JSON")
        expect(stream.reply.id == "", 'the reply to a request without a usable id has the id ""')
        stream.writer.close()
        stream = await open_turn(target, bus, {**HOLD, "label": "a" * 40, "conversation_id": "c" * 128})
        expect(stream.reply.code != "invalid_request", "a label of 40 and an id of 128 are valid")
        stream.writer.close()


@check("s4.input.turn", "4", components=["assist"], needs=["peers"])
async def input_turn(target: Target) -> None:
    """A phone's turn on the television: State and Origin show it, a second one is busy, cancel ends it."""
    async with caster(target) as bus:
        stream = await started(target, bus, HOLD)
        await target.wait_state("listening")
        expect(await target.prop("Origin") == HOLD["label"], "Origin must be the label of the turn")
        await busy(target, True, "during a turn")
        second = await open_turn(target, bus, TEXT)
        expect_code(second.reply, "busy", "a second Open")
        expect(await second.closed(), "after busy Assist must close its end")
        second.writer.close()
        for _ in range(5):
            stream.writer.write(contract.frame(contract.AUDIO, bytes(640)))
        expect(await target.prop("State") == "listening", "a second Open or sound ended the turn")
        stream.send({"type": "cancel"})
        expect_cancelled(await stream.last(), "caller", "cancel on the stream")
        stream.writer.close()
        await target.wait_state("idle", timeout=EXPIRY_WINDOW)
        await busy(target, False, "after the turn")

        async def cleared() -> bool:
            return await target.prop("Origin") == ""

        await target.wait_for(cleared, EXPIRY_WINDOW, "Origin must be empty after a cancelled turn")


@check("s4.input.television", "4", components=["assist"], needs=["peers"])
async def input_television(target: Target) -> None:
    """cancel at the television ends a phone's turn, and the phone is told so."""
    async with caster(target) as bus:
        stream = await started(target, bus, HOLD)
        await target.wait_state("listening")
        expect_ok(await target.call("cancel"), "cancel")
        expect_cancelled(await stream.last(), "tv", "cancel at the television")
        stream.writer.close()
        await target.wait_state("idle", timeout=EXPIRY_WINDOW)


@check("s4.input.stream", "4", components=["assist"], needs=["peers"])
async def input_stream(target: Target) -> None:
    """A stream that closes before end, or breaks the frame rules, cancels the turn."""
    async with caster(target) as bus:
        stream = await started(target, bus, HOLD)
        stream.writer.close()
        await busy(target, False, "after Cast closed the stream of a listening turn")
        for label, data in (
            ("an unknown frame type", contract.frame(0x7F, b"zz")),
            ("too long a sound frame", contract.frame(contract.AUDIO, bytes(contract.MAX_AUDIO + 2))),
            ("text that is not JSON", contract.frame(contract.JSON, b"zz")),
            ("an object it does not know", contract.json_frame({"type": "zz"})),
        ):
            stream = await started(target, bus, HOLD)
            stream.writer.write(data)
            await busy(target, False, f"after {label}")
            await stream.last()
            stream.writer.close()


@check("s4.input.silent", "4", components=["assist"], needs=["peers"])
async def input_silent(target: Target) -> None:
    """A silent turn changes only remote_input.busy, and a typed request is answered on the stream."""
    async with caster(target) as bus:
        await quiet(target)
        before = await target.state()
        stream = await started(target, bus, {**HOLD, "destination": "silent"})
        await busy(target, True, "during a silent turn")
        during = await target.state()
        during["remote_input"]["busy"] = False
        expect(during == before, "a silent turn changed get_state beyond remote_input.busy")
        stream.send({"type": "cancel"})
        expect_cancelled(await stream.last(), "caller", "cancel on the stream")
        stream.writer.close()
        await busy(target, False, "after the turn")
        stream = await started(target, bus, TEXT)
        last = await stream.last(ANSWER_WINDOW)
        stream.writer.close()
        expect(last["type"] != "cancelled", "nobody cancelled the typed request")
        if last["type"] == "result":
            expect(last["spoken"] == "none", "a silent turn speaks nothing")
        target.note(f"typed request: {last['type']}")
        await busy(target, False, "after the turn")
        await asyncio.sleep(QUIET_WINDOW)
        expect(not target.signals.properties, f"a silent turn changed {target.signals.properties}")


async def _answered(target: Target, bus: MessageBus, request: dict[str, Any]) -> tuple[str, float]:
    """Run a turn to the last object on its stream: which one that was, and when it came."""
    stream = await started(target, bus, request)
    if request["input"] == "audio":
        for _ in range(SPOKEN):
            stream.writer.write(contract.frame(contract.AUDIO, bytes(640)))
            await asyncio.sleep(0.02)
        stream.send({"type": "end"})
    last = await stream.last(ANSWER_WINDOW)
    stream.writer.close()
    return last["type"], stream.heard


@check("assist.phone_takes_no_sound", "5", components=["assist"], needs=["bridge", "peers"])
async def phone_takes_no_sound(target: Target) -> None:
    """A phone's turn, spoken or typed, asks the bridge for nothing, also while its answer is spoken."""
    async with caster(target) as bus:
        for what, request in (
            ("a spoken request for the television", HOLD),
            ("a typed request for the television", {**TEXT, "destination": "tv"}),
            ("a silent typed request", TEXT),
        ):
            await prepare(target)  # from idle, with no call counted yet
            last, over = await _answered(target, bus, request)
            await target.call_as_bridge("get_state")  # what Assist asked before this has reached the bridge
            asked = [call.member for call in openings(target) if call.time <= over]
            expect(not asked, f"{what} must not ask for the sound before its last object, got {asked}")
            # Until the answer has been spoken this holds only with `ducking` on. That is the default, and
            # the kit starts Assist with a fresh configuration.
            await target.wait_state("idle", timeout=SPEECH_WINDOW)
            await asyncio.sleep(QUIET_WINDOW)
            asked = [call.member for call in openings(target)]
            expect(not asked, f"with ducking on the answer to {what} must not ask for the sound, got {asked}")
            target.note(f"{what}: {last}")


@check("s9.input-lock", "9", components=["assist"], needs=["peers", "lock"])
async def input_lock(target: Target) -> None:
    """Locking cancels a phone's turn, and Open while locked is refused."""
    async with caster(target) as bus:
        stream = await started(target, bus, HOLD)
        await target.lock(True)
        expect_cancelled(await stream.last(), "locked", "locking the session")
        stream.writer.close()
        stream = await open_turn(target, bus, TEXT)
        expect_code(stream.reply, "locked", "Open while locked")
        stream.writer.close()
        state = await remote_input(target)
        expect(not state["audio"] and not state["text"], "audio and text must be false while locked")
