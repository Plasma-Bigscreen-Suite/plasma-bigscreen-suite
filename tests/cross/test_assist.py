"""Assist through the real bridge (contracts.md sections 4 and 6): `assist_activate` starts a turn
in the real Assist against its fake Home Assistant pipeline, and the bridge's `assist_completed`
event carries exactly the `last_outcome` Assist reports."""

from __future__ import annotations

import pytest


async def turn(tv, scenario, *, cancel=False):
    tv.assist_scenario = scenario
    await tv.start(components=("assist",))
    ha = tv.ha
    assist = await tv.target("assist")
    assert await ha.command("assist_activate", source="home_assistant") == {}
    await ha.until(lambda: ha.named("assist_activated"), 10, "assist_activated")
    if cancel:
        await assist.wait_state("listening", "processing", timeout=10)
        assert await ha.command("assist_cancel") == {}
    completed = await ha.until(lambda: ha.named("assist_completed"), 30, "assist_completed")
    await assist.wait_state("idle", timeout=10)
    return completed, await assist.state()


@pytest.mark.parametrize(
    ("scenario", "cancel", "outcome"),
    [
        ({}, False, "done"),
        ({"hold": True}, True, "cancelled"),
        ({"error": "stt-no-text-recognized"}, False, "error"),
    ],
    ids=["done", "cancelled", "error"],
)
async def test_assist_completed_carries_the_outcome_assist_reports(television, scenario, cancel, outcome):
    completed, state = await turn(television, scenario, cancel=cancel)
    assert state["last_outcome"] == outcome
    assert completed == [{"outcome": outcome}]
    assert television.ha.named("assist_activated") == [{}]
    assert television.ha.snapshot["components"]["assist"]["last_outcome"] == outcome
