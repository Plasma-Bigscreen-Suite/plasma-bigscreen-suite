"""The bus-tier scenarios of the plan's section 7, under the names the acceptance matrix cites.

All of them run the real bridge and the real components (support/television.py). Where a fake
stands in for the thing a scenario is about, the docstring says so."""

from __future__ import annotations

import asyncio
import json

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
