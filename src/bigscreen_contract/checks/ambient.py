"""Ambient: sections 3, 5 (the client side) and 9."""

from __future__ import annotations

from typing import Any

from .. import spec
from ..client import Target
from ..registry import SIGNAL_WINDOW, Skipped, check, expect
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

IN_STATE = ("enabled", "source", "collection", "style", "interval", "show_clock", "show_date", "show_music")
IN_STATE += ("idle_timeout",)
IN_IMMICH = ("albums", "people", "people_match", "favorites")


@check("a3.start-stop", "3", components=["ambient"])
async def start_stop(target: Target) -> None:
    """start is active, stop is idle, next needs a session, reason has a fixed form."""
    expect_code(await target.call("next"), "not_ready", "next while idle")
    expect_code(await target.call("start", reason="Not Valid"), "invalid_request", "start with a bad reason")
    expect_ok(await target.call("start", reason="contract_check"), "start")
    await target.wait_state("active")
    expect_ok(await target.call("next"), "next while active")
    expect_ok(await target.call("stop"), "stop")
    await target.wait_state("idle")


def _value(arg: spec.Arg, state: dict[str, Any]) -> Any:
    if arg.name == "collection":
        others = [c["id"] for c in state["collections"] if c["id"] != state["collection"]]
        return others[0] if others else state["collection"]
    if arg.kind == "bool":
        current = state.get(arg.name, state["immich"].get(arg.name))
        return not current if isinstance(current, bool) else True
    if arg.choices:
        current = state.get(arg.name, state["immich"].get(arg.name))
        return (
            next((c for c in arg.choices if c != current), arg.choices[0])
            if arg.name != "source"
            else "scenic"
        )
    return arg.example


@check("a3.configure", "3", components=["ambient"])
async def configure(target: Target) -> None:
    """Each setting round-trips into the result and into get_state; immich shows ids only."""
    original = await target.state()
    refused = []
    for arg in spec.AMBIENT.commands["configure"].args:
        value = _value(arg, original)
        reply = await target.call("configure", **{arg.name: value})
        if not reply.ok and reply.code in ("not_found", "unavailable") and arg.kind == "list":
            refused.append(f"{arg.name}: {reply.code}")
            continue
        result = expect_ok(reply, f"configure {arg.name}")
        expect(result.get(arg.name) == value, f"the result of configure {arg.name} must carry the new value")
        state = await target.state()
        if arg.name in IN_STATE:
            expect(state[arg.name] == value, f"get_state.{arg.name} must follow configure")
        elif arg.name in IN_IMMICH:
            expect(
                state["immich"].get(arg.name) == value, f"get_state.immich.{arg.name} must follow configure"
            )
    if refused:
        target.note("ids refused (allowed by section 1 for unknown ids): " + ", ".join(refused))
    immich = (await target.state())["immich"]
    expect(
        set(immich) <= set(spec.IMMICH_KEYS), f"immich has keys the contract does not allow: {sorted(immich)}"
    )
    expect("://" not in str(immich), "immich in get_state must not carry a URL")
    restore = {k: original[k] for k in IN_STATE}
    expect_ok(await target.call("configure", **restore), "configure back to the original settings")


@check("ambient.manual_takes_the_sound", "5", components=["ambient"], needs=["bridge"])
async def manual_takes_the_sound(target: Target) -> None:
    """A start by a person asks for the sound, maps nothing before the reply, and sends one End."""
    since = await prepare(target)
    expect_ok(await target.call("start", reason="remote"), "start")
    call = await expect_take(target, "a start", "ambient", "ambient_manual")
    await target.wait_state("active")
    await expect_held(target, call, "a session")
    expect_ok(await target.call("stop"), "stop")
    await expect_one_end(target, call)
    await expect_after_reply(target, call, "surface", since)
    await expect_abandoned(target, ("start", {"reason": "remote"}), ("stop", {}), "surface")


@check("ambient.begin_timed_out", "5", components=["ambient"], needs=["bridge"])
async def begin_timed_out(target: Target) -> None:
    """Begin without a clear answer: a late id is held while the asker is active, else List; one End."""
    await expect_late_reply(target, ("start", {"reason": "remote"}), ("stop", {}))


@check("ambient.sound_in_state", "3", components=["ambient"], needs=["bridge"])
async def sound_in_state(target: Target) -> None:
    """get_state.sound says free, busy or unknown while the sound is held, and null otherwise."""
    await expect_sound_in_state(target, ("start", {"reason": "remote"}), ("stop", {}))


@check("a9.lock", "9", components=["ambient"], needs=["lock"])
async def lock(target: Target) -> None:
    """Locked: a running session stops and start is refused."""
    expect_ok(await target.call("start"), "start")
    await target.wait_state("active")
    await target.lock(True)
    await target.wait_state("idle", timeout=SIGNAL_WINDOW)
    expect_code(await target.call("start"), "locked", "start while locked")


@check("a9.start-overrides", "9", components=["ambient"], needs=["peers"])
async def start_overrides(target: Target) -> None:
    """An explicit start runs even while Glance is fullscreen, Assist listens and a video plays."""
    from ..fakes.assist import AssistModel
    from ..fakes.glance import GlanceModel
    from ..fakes.mpris import FakePlayer
    from ..fakes.service import NameTaken, serve

    connections = []
    served = []
    try:
        for model, state in ((GlanceModel(), "fullscreen"), (AssistModel(), "listening")):
            bus = await target.peers()
            connections.append(bus)
            try:
                served.append(await serve(bus, model))
            except NameTaken:
                raise Skipped(f"{model.spec.bus_name} is already on this bus") from None
            model.force_state(state)
        await FakePlayer(connections[0], "contract_video").start()
        expect_ok(await target.call("start", reason="remote"), "an explicit start beside a busy television")
        await target.wait_state("active")
    finally:
        for entry in served:
            await entry.close()
        for bus in connections:
            bus.disconnect()
