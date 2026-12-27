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

from .. import spec
from ..client import Target
from ..fakes.bridge import Call
from ..fakes.service import TESTING_NAME, TESTING_PATH
from ..registry import QUIET_WINDOW, SIGNAL_WINDOW, Skipped, expect

REPLY_HELD = 0.3  # seconds the fake bridge waits before it answers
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


def _openings(target: Target) -> list[Call]:
    return [c for c in target.bridge.calls if c.member in ("Begin", "Guard")]


async def _opened(target: Target, what: str, owner: str, reason: str | None, member: str) -> Call:
    calls = await target.wait_for(
        lambda: _openings(target), SIGNAL_WINDOW, "no Begin or Guard reached the bridge"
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
        await target.wait_for(
            lambda: _openings(target), SIGNAL_WINDOW, "no Begin or Guard reached the bridge"
        )
        since = time.monotonic()
        reply = await target.call(stop[0], **stop[1])
        waited = _openings(target)[0].replied is not None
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
    await expect_one_end(target, _openings(target)[0])
    expect(await is_quiet(), message)
    late = [at for name, at in await _journal(target) or [] if name == event and at >= since]
    expect(not late, f"a {event} started after the {stop[0]}")


async def expect_one_end(target: Target, call: Call) -> None:
    """After the surface or the sound is gone: one End for the id, and no other interruption."""

    def ends() -> list[Call]:
        return ends_of(target, call)

    await target.wait_for(ends, SIGNAL_WINDOW, f"no End for {call.id}, the id {call.member} returned")
    started = time.monotonic()
    while time.monotonic() - started < QUIET_WINDOW / 3:
        await target.state()
    expect(len(ends()) == 1, f"exactly one End for {call.id}, got {len(ends())}")
    opened = len(_openings(target))
    expect(opened == 1, f"exactly one Begin or Guard, got {opened}")
