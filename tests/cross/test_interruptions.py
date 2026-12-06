"""Media interruptions (contracts.md section 5): the real Glance asks the real bridge to pause the
players for a fullscreen overlay with pause_media, and the bridge resumes them afterwards, also when
Glance dies without saying so."""

from __future__ import annotations

import json

from .test_glance import notification


async def interruptions(tv) -> list[dict]:
    return json.loads(await tv.bridge("Interruptions", "List"))


def follows(ha, player) -> bool:
    """Whether the bridge's media sessions list the player."""
    return any(s.get("bus_name") == player.bus_name for s in ha.snapshot.get("sessions", []))


async def test_fullscreen_with_pause_media_pauses_and_resumes_the_player(television):
    tv = await television.start(components=("glance",))
    ha = tv.ha
    glance = await tv.target("glance")
    player = await tv.player("crosstest")
    await ha.until(lambda: follows(ha, player), 10, "the player in the bridge's sessions")
    overlay_id = (
        await ha.command(
            "glance_show", **notification(duration=0, presentation="fullscreen", pause_media=True)
        )
    )["overlay_id"]
    await glance.wait_state("fullscreen", timeout=5)
    await glance.wait_for(lambda: player.status == "Paused", 5, f"the player was not paused: {player.calls}")
    assert player.calls == ["Pause"]
    held = await interruptions(tv)
    assert [entry["owner"] for entry in held] == ["glance"], held
    await ha.command("glance_dismiss", overlay_id=overlay_id)
    await glance.wait_state("idle", timeout=5)
    await glance.wait_for(
        lambda: player.status == "Playing", 5, f"the player was not resumed: {player.calls}"
    )
    assert player.calls == ["Pause", "Play"]
    assert await interruptions(tv) == []


async def test_a_killed_glance_does_not_leave_the_player_paused(television):
    tv = await television.start(components=("glance",))
    ha = tv.ha
    glance = await tv.target("glance")
    player = await tv.player("crosstest")
    await ha.until(lambda: follows(ha, player), 10, "the player in the bridge's sessions")
    await ha.command("glance_show", **notification(duration=0, presentation="fullscreen", pause_media=True))
    await glance.wait_state("fullscreen", timeout=5)
    await glance.wait_for(lambda: player.status == "Paused", 5, f"the player was not paused: {player.calls}")
    await tv.kill("glance")
    await glance.wait_for(
        lambda: player.status == "Playing", 10, f"not resumed after the kill: {player.calls}"
    )
    assert player.calls == ["Pause", "Play"]
    assert await interruptions(tv) == []
