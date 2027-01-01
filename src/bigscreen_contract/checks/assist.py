"""Assist: sections 4, 5 (the client side) and 9."""

from __future__ import annotations

from ..client import Target
from ..registry import EXPIRY_WINDOW, Skipped, check, expect
from .common import expect_code, expect_ok
from .takeover import (
    expect_abandoned,
    expect_after_reply,
    expect_held,
    expect_late_reply,
    expect_one_end,
    expect_sound_in_state,
    expect_take,
    prepare,
)


@check("s4.mute", "4", components=["assist"])
async def mute(target: Target) -> None:
    """set_muted answers {muted} and microphone.muted follows."""
    original = (await target.state())["microphone"]["muted"]
    for value in (not original, original):
        result = expect_ok(await target.call("set_muted", muted=value), "set_muted")
        expect(result == {"muted": value}, f"set_muted must answer {{muted: {value}}}, got {result}")
        expect(
            (await target.state())["microphone"]["muted"] == value, "microphone.muted must follow set_muted"
        )


@check("s4.wake-word", "4", components=["assist"])
async def wake_word(target: Target) -> None:
    """set_wake_word answers the wake_word object; enabled with mode off and unknown modes are refused."""
    original = (await target.state())["wake_word"]
    result = expect_ok(await target.call("set_wake_word", enabled=False), "set_wake_word enabled: false")
    expect({"enabled", "mode", "phrases"} <= set(result), "the result must be the wake_word object")
    expect(result["enabled"] is False, "the result must have enabled: false")
    expect(result["mode"] == original["mode"], "enabled: false keeps the stored mode")
    expect((await target.state())["wake_word"]["enabled"] is False, "get_state.wake_word must follow")
    reply = await target.call("set_wake_word", enabled=True, mode="off")
    expect_code(reply, "invalid_request", "enabled: true with mode off")
    expect_code(
        await target.call("set_wake_word", enabled=True, mode="zz"), "invalid_request", "an unknown mode"
    )
    restore = {"enabled": original["enabled"], "mode": original["mode"]}
    expect_ok(await target.call("set_wake_word", **restore), "set_wake_word back to the original")


@check("s4.activate-cancel", "4", components=["assist"])
async def activate_cancel(target: Target) -> None:
    """activate is ok or unavailable; cancel is always ok and returns to idle."""
    reply = await target.call("activate", source="cli")
    expect(reply.ok or reply.code == "unavailable", f"activate answered {reply.code}: {reply.message}")
    target.note("activate: " + ("ok" if reply.ok else "unavailable"))
    expect_ok(await target.call("cancel"), "cancel")
    await target.wait_state("idle", timeout=EXPIRY_WINDOW)
    if reply.ok:
        outcome = (await target.state())["last_outcome"]
        expect(outcome == "cancelled", f"last_outcome after a cancel must be cancelled, got {outcome!r}")
    expect_ok(await target.call("cancel"), "cancel while idle")


@check("assist.speech_takes_the_sound", "5", components=["assist"], needs=["bridge"])
async def speech_takes_the_sound(target: Target) -> None:
    """A turn asks for the sound at its start, is silent until the reply, and sends one End."""
    since = await prepare(target)
    reply = await target.call("activate", source="remote")
    if reply.code == "unavailable":
        raise Skipped("activate is unavailable here: no turn could start")
    expect_ok(reply, "activate")
    call = await expect_take(target, "a turn", "assist", "assist_speech")
    await expect_held(target, call, "a turn", may_finish=True)
    expect_ok(await target.call("cancel"), "cancel")
    await expect_one_end(target, call)
    # Nothing need be spoken in a turn without an answer.
    await expect_after_reply(target, call, "sound", since, required=False)
    await expect_abandoned(target, ("activate", {"source": "remote"}), ("cancel", {}), "sound")


@check("assist.begin_timed_out", "5", components=["assist"], needs=["bridge"])
async def begin_timed_out(target: Target) -> None:
    """Begin without a clear answer: a late id is held while the asker is active, else List; one End."""
    await expect_late_reply(target, ("activate", {"source": "remote"}), ("cancel", {}))


@check("assist.sound_in_state", "4", components=["assist"], needs=["bridge"])
async def sound_in_state(target: Target) -> None:
    """get_state.sound says free, busy or unknown while the sound is held, and null otherwise."""
    await expect_sound_in_state(target, ("activate", {"source": "remote"}), ("cancel", {}))


@check("s9.lock", "9", components=["assist"], needs=["lock"])
async def lock(target: Target) -> None:
    """Locked: activate is refused."""
    unlocked = await target.call("activate", source="remote")
    await target.call("cancel")
    await target.wait_state("idle", timeout=EXPIRY_WINDOW)
    await target.lock(True)
    reply = await target.call("activate", source="remote")
    allowed = ("locked",) if unlocked.ok else ("locked", "unavailable")
    expect(
        not reply.ok and reply.code in allowed,
        f"activate while locked must be refused with locked, got {reply.code}",
    )
