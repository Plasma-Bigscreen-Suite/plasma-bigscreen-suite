"""Ambient through the real bridge (contracts.md sections 3 and 6), and its idle start held off by
the real Glance and the real Assist (section 9).

Idleness comes from Ambient's test idle source (a FIFO, built with AMBIENT_TEST_HOOKS), since there
is no compositor here to report it; everything else is the real service."""

from __future__ import annotations

import asyncio

from .support.ha import BridgeRefused
from .test_glance import notification

HELD_OFF = 3.0  # seconds Ambient must stay idle while something blocks it
IDLE_TIME = 30  # seconds: the shortest idle_timeout Ambient accepts (section 3)


async def enabled(tv, **settings):
    await tv.ha.command("ambient_configure", enabled=True, **settings)


async def starts_after_the_hold(ambient):
    """Ambient may start as soon as the hold lets go, or count the idle time again first (Ambient
    0.6.4 and later: a film is longer than the idle time, so the time a hold lasted does not
    count). Either way it has started once the idle time has passed."""
    await ambient.wait_state("active", timeout=IDLE_TIME + 15)


async def stays_idle(target, seconds=HELD_OFF):
    deadline = asyncio.get_running_loop().time() + seconds
    while asyncio.get_running_loop().time() < deadline:
        assert await target.prop("State") == "idle", "Ambient started although something blocks it"
        await asyncio.sleep(0.1)


async def test_start_next_and_stop_through_the_bridge(television):
    tv = await television.start(components=("ambient",))
    ha = tv.ha
    ambient = await tv.target("ambient")
    assert await ha.command("ambient_start", reason="cross_test") == {}
    await ambient.wait_state("active", timeout=5)
    started = await ha.until(lambda: ha.named("ambient_started"), 10, "ambient_started")
    state = await ambient.state()
    assert started == [{"source": state["source"], "collection": state["collection"]}]
    assert ha.snapshot["components"]["ambient"]["state"] == "active"
    assert await ha.command("ambient_next") == {}
    assert await ha.command("ambient_stop") == {}
    await ambient.wait_state("idle", timeout=5)
    assert await ha.until(lambda: ha.named("ambient_stopped"), 10, "ambient_stopped") == [{}]


async def test_next_while_idle_is_not_ready_through_the_bridge(television):
    tv = await television.start(components=("ambient",))
    try:
        await tv.ha.command("ambient_next")
    except BridgeRefused as refused:
        assert refused.code == "not_ready"
    else:
        raise AssertionError("ambient_next while idle must be refused with not_ready")


async def test_idle_starts_ambient_when_nothing_blocks_it(television):
    tv = await television.start(components=("glance", "ambient", "assist"))
    ambient = await tv.target("ambient")
    await enabled(tv)
    tv.idle(True)
    await ambient.wait_state("active", timeout=10)
    tv.idle(False)
    await ambient.wait_state("idle", timeout=10)


async def test_a_fullscreen_glance_holds_off_the_idle_start(television):
    tv = await television.start(components=("glance", "ambient", "assist"))
    ha = tv.ha
    ambient, glance = await tv.target("ambient"), await tv.target("glance")
    await enabled(tv, idle_timeout=IDLE_TIME)
    overlay_id = (await ha.command("glance_show", **notification(duration=0, presentation="fullscreen")))[
        "overlay_id"
    ]
    await glance.wait_state("fullscreen", timeout=5)
    tv.idle(True)
    await stays_idle(ambient)
    await ha.command("glance_dismiss", overlay_id=overlay_id)
    await glance.wait_state("idle", timeout=5)
    await starts_after_the_hold(ambient)


async def test_an_active_assistant_holds_off_the_idle_start(television):
    tv = television
    tv.assist_scenario = {"hold": True}  # Home Assistant never answers: the turn stays open
    await tv.start(components=("glance", "ambient", "assist"))
    ha = tv.ha
    ambient, assist = await tv.target("ambient"), await tv.target("assist")
    await enabled(tv, idle_timeout=IDLE_TIME)
    assert await ha.command("assist_activate", source="home_assistant") == {}
    await assist.wait_state("listening", "processing", timeout=10)
    tv.idle(True)
    await stays_idle(ambient)
    assert await assist.prop("State") != "idle", "the turn ended by itself; the hold did not work"
    await ha.command("assist_cancel")
    await assist.wait_state("idle", timeout=10)
    await starts_after_the_hold(ambient)
