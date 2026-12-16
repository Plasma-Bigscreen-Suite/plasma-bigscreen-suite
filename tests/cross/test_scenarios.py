"""The bus-tier scenarios of the plan's section 7, under the names the acceptance matrix cites.

All of them run the real bridge and the real components (support/television.py). Where a fake
stands in for the thing a scenario is about, the docstring says so."""

from __future__ import annotations

import asyncio
import json

import pytest

from .support.ha import BridgeRefused
from .test_glance import notification, overlay_event

DOOR = "camera.front_door"


async def listed(tv) -> list[dict]:
    return json.loads(await tv.bridge("Interruptions", "List"))


def follows(ha, *players) -> bool:
    names = {s.get("bus_name") for s in ha.snapshot.get("sessions", [])}
    return all(player.bus_name in names for player in players)


async def no_more_calls(player, seconds=1.5):
    before = list(player.calls)
    await asyncio.sleep(seconds)
    assert player.calls == before, f"unexpected calls: {player.calls[len(before) :]}"


async def test_doorbell_passive_keeps_playing(television):
    tv = await television.start(components=("glance",))
    ha = tv.ha
    glance = await tv.target("glance")
    player = await tv.player("crosstest")
    await ha.until(lambda: follows(ha, player), 10, "the player in the bridge's sessions")
    doorbell = {"type": "camera", "entity": DOOR, "sources": ha.sources(DOOR)}
    await ha.command("glance_show", content=doorbell, duration=0)
    await glance.wait_state("passive", timeout=5)
    await no_more_calls(player)
    assert player.status == "Playing" and "Pause" not in player.calls
    assert await listed(tv) == []
    shown = await ha.until(lambda: ha.named("overlay_shown"), 10, "overlay_shown")
    assert shown[0]["content_type"] == "camera" and "http" not in json.dumps(shown)


async def test_expand_begins_interruption_before_focus(television):
    """Expanding a passive overlay with pause_media pauses the player through the bridge. The
    order the plan named (Begin's reply before State becomes fullscreen) is no longer the contract:
    section 9 now orders Begin's reply before the focus surface is mapped, which cannot be seen
    without a compositor (simulated)."""
    tv = await television.start(components=("glance",))
    ha = tv.ha
    glance = await tv.target("glance")
    player = await tv.player("crosstest")
    await ha.until(lambda: follows(ha, player), 10, "the player in the bridge's sessions")
    overlay_id = (
        await ha.command("glance_show", **notification(duration=0, expandable=True, pause_media=True))
    )["overlay_id"]
    await glance.wait_state("passive", timeout=5)
    assert player.calls == []
    await ha.command("glance_expand", overlay_id=overlay_id)
    await glance.wait_state("fullscreen", timeout=5)
    await glance.wait_for(lambda: player.status == "Paused", 5, f"not paused: {player.calls}")
    held = await listed(tv)
    assert [(entry["owner"], len(entry["players"])) for entry in held] == [("glance", 1)], held
    assert await ha.until(lambda: ha.named("overlay_expanded"), 10, "overlay_expanded") == [
        overlay_event(ha, overlay_id, "fullscreen")
    ]


async def fullscreen_with_pause(tv):
    result = await tv.ha.command(
        "glance_show", **notification(duration=0, presentation="fullscreen", pause_media=True)
    )
    return result["overlay_id"]


async def test_dismiss_resumes_only_what_was_paused(television):
    tv = await television.start(components=("glance",))
    ha = tv.ha
    glance = await tv.target("glance")
    playing = await tv.player("crossplaying")
    paused = await tv.player("crosspaused", status="Paused")
    await ha.until(lambda: follows(ha, playing, paused), 10, "both players in the bridge's sessions")
    overlay_id = await fullscreen_with_pause(tv)
    await glance.wait_for(lambda: playing.status == "Paused", 5, f"not paused: {playing.calls}")
    await ha.command("glance_dismiss", overlay_id=overlay_id)
    await glance.wait_for(lambda: playing.status == "Playing", 5, f"not resumed: {playing.calls}")
    await no_more_calls(paused)
    assert playing.calls == ["Pause", "Play"] and paused.calls == []
    assert await listed(tv) == []


@pytest.mark.parametrize("change", ["track", "stopped", "resumed"])
async def test_dismiss_leaves_changed_or_user_resumed_players(television, change):
    tv = await television.start(components=("glance",))
    ha = tv.ha
    glance = await tv.target("glance")
    player = await tv.player("crosstest")
    await ha.until(lambda: follows(ha, player), 10, "the player in the bridge's sessions")
    overlay_id = await fullscreen_with_pause(tv)
    await glance.wait_for(lambda: player.status == "Paused", 5, f"not paused: {player.calls}")
    if change == "track":
        player.set_track("track-2")
    elif change == "stopped":
        player.set_status("Stopped")
    else:
        player.set_status("Playing")
    await asyncio.sleep(1)  # the bridge sees the change
    await ha.command("glance_dismiss", overlay_id=overlay_id)
    await glance.wait_state("idle", timeout=5)
    await no_more_calls(player)
    assert player.calls == ["Pause"], player.calls
    assert await listed(tv) == []


async def test_self_pausing_player_is_resumed(television):
    """A player that does not obey Pause but pauses itself a moment later, as Stremio TV does when
    it loses focus (simulated: a fake player stands in for the application)."""
    tv = await television.start(components=("glance",))
    ha = tv.ha
    glance = await tv.target("glance")
    player = await tv.player("crosstest")
    await ha.until(lambda: follows(ha, player), 10, "the player in the bridge's sessions")
    obeys = player._command

    def ignore_pause(member, status):
        if member == "Pause":
            player.calls.append(member)
            asyncio.get_running_loop().call_later(0.3, player.set_status, "Paused")
        else:
            obeys(member, status)

    player._command = ignore_pause
    overlay_id = await fullscreen_with_pause(tv)
    await glance.wait_for(lambda: player.status == "Paused", 5, f"not paused: {player.calls}")
    await asyncio.sleep(1)
    await ha.command("glance_dismiss", overlay_id=overlay_id)
    await glance.wait_for(lambda: player.status == "Playing", 5, f"not resumed: {player.calls}")


async def test_direct_fullscreen_camera(television):
    tv = await television.start(components=("glance",))
    ha = tv.ha
    glance = await tv.target("glance")
    await ha.command("glance_open", experience="camera", params={"entity": DOOR, "sources": ha.sources(DOOR)})
    await glance.wait_state("fullscreen", timeout=5)
    state = await glance.state()
    assert state["experience"] == "camera"
    await ha.until(lambda: any(seen.signed for seen in tv.camera.requests), 15, "a request at the camera")
    assert all(seen.signed for seen in tv.camera.requests)
    assert "http" not in json.dumps(state)


async def test_tv_controls(television):
    tv = await television.start(components=("glance",))
    ha = tv.ha
    glance = await tv.target("glance")
    await ha.command("glance_open", experience="tv-controls")
    await glance.wait_state("fullscreen", timeout=5)
    assert (await glance.state())["experience"] == "tv-controls"
    assert await ha.until(lambda: ha.named("experience_opened"), 10, "experience_opened") == [
        {"experience": "tv-controls"}
    ]
    await ha.command("glance_minimize")
    await glance.wait_state("idle", timeout=5)
    assert await ha.until(lambda: ha.named("experience_closed"), 10, "experience_closed") == [
        {"experience": "tv-controls"}
    ]


async def test_assist_and_glance_coexist(television):
    tv = television
    tv.assist_scenario = {"hold": True}
    await tv.start(components=("glance", "assist"))
    ha = tv.ha
    glance, assist = await tv.target("glance"), await tv.target("assist")
    overlay_id = (await ha.command("glance_show", **notification(duration=0, presentation="fullscreen")))[
        "overlay_id"
    ]
    await glance.wait_state("fullscreen", timeout=5)
    assert await ha.command("assist_activate", source="home_assistant") == {}
    await assist.wait_state("listening", "processing", timeout=10)
    await ha.until(lambda: ha.component("assist")["state"] != "idle", 10, "Assist's state in the snapshot")
    assert await glance.prop("State") == "fullscreen"
    assert (await glance.state())["active"]["overlay_id"] == overlay_id
    await ha.command("assist_cancel")


async def refused(ha, command, **arguments) -> str:
    try:
        await ha.command(command, **arguments)
    except BridgeRefused as refusal:
        return refusal.code
    return "ok"


async def test_lock_refuses(television):
    tv = await television.start()
    ha = tv.ha
    glance = await tv.target("glance")
    await ha.command("glance_show", **notification(duration=0))
    await glance.wait_state("passive", timeout=5)
    await tv.lock(True)
    await glance.wait_state("idle", timeout=5)
    camera = {"type": "camera", "entity": DOOR, "sources": ha.sources(DOOR)}
    assert await refused(ha, "glance_show", content=camera) == "locked"
    assert await refused(ha, "ambient_start") == "locked"
    assert await refused(ha, "assist_activate", source="home_assistant") == "locked"


async def test_absent_component_is_unsupported(television):
    """The entities of section 7 are the integration's; here only the snapshot is checked
    (simulated for the entities)."""
    tv = await television.start(components=("glance", "assist"))
    ha = tv.ha
    assert await refused(ha, "ambient_start") == "unsupported"
    assert "ambient" not in ha.snapshot["components"]
    await tv.start_component("ambient")
    await ha.until(
        lambda: {"component": "ambient"} in ha.named("component_available"), 15, "component_available"
    )
    assert "ambient" in ha.snapshot["components"]
    assert await ha.command("ambient_stop") == {}


async def test_home_assistant_reconnects(television):
    tv = await television.start(components=("glance",))
    ha = tv.ha
    glance = await tv.target("glance")
    overlay_id = (await ha.command("glance_show", **notification(duration=0)))["overlay_id"]
    await glance.wait_state("passive", timeout=5)
    await ha.close()
    again = type(ha)(tv.port, tv.token)
    tv.ha = again
    await again.connect()
    assert again.snapshot["components"]["glance"]["active"]["overlay_id"] == overlay_id
    await again.command("glance_dismiss", overlay_id=overlay_id)
    await glance.wait_state("idle", timeout=5)


async def test_camera_source_fallback(television):
    tv = await television.start(components=("glance",))
    ha = tv.ha
    glance = await tv.target("glance")
    tv.camera.fail("close")
    await ha.command(
        "glance_show", content={"type": "camera", "entity": DOOR, "sources": ha.sources(DOOR)}, duration=0
    )
    await glance.wait_state("passive", timeout=5)
    await ha.until(
        lambda: any("camera_proxy/" in seen.path for seen in tv.camera.requests), 20, "a snapshot request"
    )
    tv.camera.fail(None)
    count = len(tv.camera.requests)
    await ha.until(lambda: len(tv.camera.requests) > count, 20, "requests after the stream works again")
