"""Taking the sound (section 5, "Who takes the sound"): what the component checks share.

A check holds the bridge's reply back for a moment and then looks at what the component did
meanwhile. Mapped surfaces and sound are not visible on the bus, and `State` may change before the
reply, so the order comes from the `Journal` of the Testing interface. The fakes serve it; a
component's own launch script may. Without it the check says that the order was not checked.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from typing import Any

from dbus_next import MessageType
from dbus_next.errors import DBusError

from .. import spec
from ..client import Target
from ..fakes.bridge import Call
from ..fakes.service import TESTING_NAME, TESTING_PATH
from ..registry import QUIET_WINDOW, SIGNAL_WINDOW, Skipped, expect

REPLY_HELD = 0.3  # seconds the fake bridge waits before it answers
TAKE_DEADLINE = 4.5  # seconds an owner waits for `Begin` (section 5, step 1)
PAST_DEADLINE = 1.0  # after that, every owner has gone on without the reply
STOP_HELD = 1.0  # at most, while the check stops what waits for the answer (section 5, step 5)


async def prepare(target: Target) -> float:
    """Skip a component without the policy; hold the bridge's replies; the time of the start."""
    if spec.SOUND_TAKEOVER not in ((await target.state()).get("features") or []):
        raise Skipped(f"get_state.features does not list {spec.SOUND_TAKEOVER}: an older release")

    async def hold(_call: Call) -> str:
        await asyncio.sleep(REPLY_HELD)
        return await target.prop("State")

    target.bridge.on_begin = hold
    target.bridge.calls.clear()
    return time.monotonic()


def openings(target: Target) -> list[Call]:
    """The calls that start an interruption."""
    return [c for c in target.bridge.calls if c.member in ("Begin", "Guard")]


async def _opened(target: Target, what: str, owner: str, reason: str | None, member: str) -> Call:
    calls = await target.wait_for(
        lambda: openings(target), SIGNAL_WINDOW, "no Begin or Guard reached the bridge"
    )
    call = calls[0]
    expect(call.member == member, f"{what} must call {member}, not {call.member}")
    expect(call.arguments[0] == owner, f"the owner must be {owner}, got {call.arguments[0]!r}")
    if reason is not None:
        expect(call.arguments[1] == reason, f"the reason must be {reason}, got {call.arguments[1]!r}")
    await target.wait_for(
        lambda: call.replied is not None, SIGNAL_WINDOW, f"the bridge could not answer {member}"
    )
    target.note(f"State seen during {member}: {call.observed}")
    return call


async def expect_take(target: Target, what: str, owner: str, reason: str) -> Call:
    """The first call is `Begin` with the options that ask for the sound."""
    call = await _opened(target, what, owner, reason, "Begin")
    options = call.options or {}
    expect(options.get("release_audio") is True, f"Begin needs release_audio: true, got {call.options}")
    expect(options.get("resume") is True, f"Begin needs resume: true, got {call.options}")
    return call


async def expect_guard(target: Target, what: str, owner: str) -> Call:
    """The first call is `Guard`: the players go on."""
    return await _opened(target, what, owner, None, "Guard")


async def _journal(target: Target) -> list[tuple[str, float]] | None:
    reply = await target.dbus(TESTING_NAME, "Journal", path=TESTING_PATH)
    if reply.message_type != MessageType.METHOD_RETURN:
        return None
    return [(event, at) for event, at in json.loads(reply.body[0])]


async def expect_after_reply(
    target: Target, call: Call, event: str, since: float, *, required: bool = True
) -> None:
    """Every `event` since the start of the check came after the bridge answered `call`."""
    journal = await _journal(target)
    if journal is None:
        target.note(f"order not checked: the component has no journal of its {event}")
        return
    times = [at for name, at in journal if name == event and at >= since]
    expect(times or not required, f"the component recorded no {event}")
    if not times:
        target.note(f"no {event} recorded, order not exercised")
    expect(
        all(at >= call.replied for at in times),
        f"the {event} came before the bridge answered {call.member}: wait for the reply",
    )


def ends_of(target: Target, call: Call) -> list[Call]:
    return [c for c in target.bridge.calls if c.member == "End" and c.arguments[0] == call.id]


async def expect_held(target: Target, call: Call, what: str, *, may_finish: bool = False) -> None:
    """No End for the id for a while, although nobody stopped `what`; a turn may finish by itself."""
    quiet = target.spec.quiet_state
    started = time.monotonic()
    while time.monotonic() - started < QUIET_WINDOW / 3:
        ended = ends_of(target, call)  # read before the state: a turn that finished may have ended it
        state = (await target.state())["state"]
        if state == quiet and may_finish:
            target.note(f"{what} finished by itself")
            return
        expect(state != quiet, f"{what} went away by itself")
        expect(not ended, f"End for {call.id} came while it was still shown or running: {what}")


async def expect_abandoned(
    target: Target, start: tuple[str, dict[str, Any]], stop: tuple[str, dict[str, Any]], event: str
) -> None:
    """`stop` before the bridge answered is carried out: nothing starts, and the id is ended once."""
    await prepare(target)
    stopped = asyncio.Event()

    async def hold(_call: Call) -> None:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stopped.wait(), STOP_HELD)

    target.bridge.on_begin = hold
    starting = asyncio.create_task(target.call(start[0], **start[1]))
    try:
        await target.wait_for(lambda: openings(target), SIGNAL_WINDOW, "no Begin or Guard reached the bridge")
        since = time.monotonic()
        reply = await target.call(stop[0], **stop[1])
        waited = openings(target)[0].replied is not None
    finally:
        stopped.set()
        await starting  # what it answers after it was stopped is not specified
    expect(not waited, f"{stop[0]} was not answered within {STOP_HELD:g} s while Begin was unanswered")
    expect(reply.ok, f"{stop[0]} while the bridge has not answered must be ok, got {reply.code}")
    quiet = target.spec.quiet_state
    message = f"State must be {quiet} after the {stop[0]}, also once the bridge has answered"

    async def is_quiet() -> bool:
        return (await target.state())["state"] == quiet

    await target.wait_for(is_quiet, SIGNAL_WINDOW, message)
    await expect_one_end(target, openings(target)[0])
    expect(await is_quiet(), message)
    late = [at for name, at in await _journal(target) or [] if name == event and at >= since]
    expect(not late, f"a {event} started after the {stop[0]}")


async def expect_late_reply(
    target: Target, start: tuple[str, dict[str, Any]], stop: tuple[str, dict[str, Any]]
) -> None:
    """The bridge starts the interruption and answers too late: once while what asked is still active,
    and once after it has ended. Then it answers in time, with an error that does not say so."""
    await _late_reply(target, start, stop, "a late reply")
    await _late_reply(target, start, stop, None)
    await _late_reply(target, start, stop, "an unclear error")


async def _starts(target: Target, starting: asyncio.Task, command: str) -> Call:
    """The `Begin` of a session that must start, whatever the bridge says; Skipped when none can."""
    message = "no Begin reached the bridge"
    deadline = time.monotonic() + SIGNAL_WINDOW
    await target.wait_for(lambda: openings(target) or starting.done(), SIGNAL_WINDOW, message)
    reply = await starting
    if reply.code == "unavailable":
        raise Skipped(f"{command} is unavailable here")
    # The reply may be here before the bridge, on its own connection, has recorded the call.
    await target.wait_for(lambda: openings(target), max(0.0, deadline - time.monotonic()), message)
    expect(reply.ok, f"{command} must go on without the bridge's reply, got {reply.code}")
    return openings(target)[0]


async def expect_sound(target: Target, value: str | None, when: str, *, stays: bool = False) -> None:
    """`stays`: also for a while after that, for a value that was right before the bridge answered."""
    message = f"get_state.sound must be {value!r} {when}"

    async def said() -> bool:  # `State` may change before the bridge has answered
        state = await target.state()
        expect("sound" in state, "get_state lacks 'sound'")
        if value is not None and state["state"] == target.spec.quiet_state:
            target.note("it finished by itself")
            return True
        return state["sound"] == value

    await target.wait_for(said, SIGNAL_WINDOW, message)
    started = time.monotonic()
    while stays and time.monotonic() - started < QUIET_WINDOW / 3:
        expect(await said(), message)


async def expect_sound_in_state(
    target: Target, start: tuple[str, dict[str, Any]], stop: tuple[str, dict[str, Any]]
) -> None:
    """`get_state.sound` for each answer of the bridge, and null while nothing is held."""
    await prepare(target)

    async def session(value: str | None, when: str) -> None:
        target.bridge.calls.clear()
        await _starts(target, asyncio.create_task(target.call(start[0], **start[1])), start[0])
        await expect_sound(target, value, when, stays=value is None)
        reply = await target.call(stop[0], **stop[1])
        expect(reply.ok, f"{stop[0]} must be ok, got {reply.code}")
        await target.wait_state(target.spec.quiet_state)
        await expect_sound(target, None, f"after the {stop[0]}")

    await expect_sound(target, None, "while idle")
    limit = target.bridge.limit
    try:
        for released, value in ((True, "free"), (False, "busy"), (None, "unknown")):
            target.bridge.sound = [{"player": "contract", "app": None, "released": released}]
            await session(value, f"when a player answered released: {json.dumps(released)}")
        target.bridge.limit = 0  # `Busy`: it goes on, and nothing is held
        await session(None, "when the bridge gave no hold")
    finally:
        target.bridge.sound, target.bridge.limit = [], limit


async def _late_reply(
    target: Target,
    start: tuple[str, dict[str, Any]],
    stop: tuple[str, dict[str, Any]],
    answered: str | None,
) -> None:
    """`answered`: what comes while what asked is still active, or None."""
    failing = answered == "an unclear error"
    await prepare(target)
    target.bridge.lists.clear()
    answer = asyncio.Event()

    async def hold(_call: Call) -> None:
        if failing:
            raise DBusError("org.freedesktop.DBus.Error.NoReply", "the kit says nothing else")
        await answer.wait()

    async def expect_untouched(when: str) -> None:
        listed, ended = bool(target.bridge.lists), bool(ends_of(target, call))  # before the state
        if (await target.state())["state"] == target.spec.quiet_state:
            target.note("it finished by itself")
            return
        expect(not listed, f"List was called {when}: wait until what asked has ended")
        expect(not ended, f"End was sent {when}")

    target.bridge.on_reply = hold
    starting = asyncio.create_task(target.call(start[0], **start[1]))
    try:
        call = await _starts(target, starting, start[0])
        deadline = 0.0 if failing else TAKE_DEADLINE
        await asyncio.sleep(max(0.0, call.time + deadline + PAST_DEADLINE - time.monotonic()))
        expect(len(openings(target)) == 1, "a second Begin came after the one without a clear answer")
        when = "after an unclear error, " if failing else ""
        await expect_untouched(when + "while what asked was still active")
        await expect_sound(target, None, "while the bridge has named no interruption")
        if answered == "a late reply":
            answer.set()
            await asyncio.sleep(QUIET_WINDOW / 3)
            await expect_untouched("after a late reply, while what asked was still active")
            await expect_sound(target, "free", "after a late reply")
        reply = await target.call(stop[0], **stop[1])
        expect(reply.ok, f"{stop[0]} must be ok, got {reply.code}")
        await target.wait_state(target.spec.quiet_state)
        if answered != "a late reply":
            message = f"no List within {SIGNAL_WINDOW:g} s after the {stop[0]}, with no clear answer"
            await target.wait_for(lambda: target.bridge.lists, SIGNAL_WINDOW, message)
            message = f"the listed id {call.id} was not ended after the {stop[0]}"
            await target.wait_for(lambda: ends_of(target, call), SIGNAL_WINDOW, message)
            answer.set()
        await expect_one_end(target, call)
    finally:
        answer.set()
        target.bridge.on_reply = None
        starting.cancel()


async def expect_one_end(target: Target, call: Call) -> None:
    """After the surface or the sound is gone: one End for the id, and no other interruption."""

    def ends() -> list[Call]:
        return ends_of(target, call)

    await target.wait_for(ends, SIGNAL_WINDOW, f"no End for {call.id}, the id {call.member} returned")
    started = time.monotonic()
    while time.monotonic() - started < QUIET_WINDOW / 3:
        await target.state()
    expect(len(ends()) == 1, f"exactly one End for {call.id}, got {len(ends())}")
    opened = len(openings(target))
    expect(opened == 1, f"exactly one Begin or Guard, got {opened}")
