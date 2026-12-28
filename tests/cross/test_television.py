"""The harness by itself (support/television.py): what needs no build of a component."""

import asyncio
import json

import pytest

from .support.television import Television


@pytest.fixture
async def tv():
    television = Television({})
    await television.start(components=(), bridge=False)
    yield television
    await television.close()


async def test_a_frozen_program_stays_on_the_bus_and_answers_once_thawed(tv):
    await tv.start_fake_glance()
    glance = await tv.target("glance")
    assert (await glance.state())["state"] == "idle"
    tv.freeze("glance")
    asked = asyncio.create_task(glance.state())
    done, _ = await asyncio.wait({asked}, timeout=0.5)
    assert not done and await tv.owned("org.bigscreen.Glance")
    tv.thaw("glance")
    assert (await asyncio.wait_for(asked, 5))["state"] == "idle"


async def test_only_the_voice_counts_as_spoken(tv):
    assert tv.spoken() == []
    log = tv.root / "television" / "state" / "cross-assist" / "stubs.jsonl"
    log.parent.mkdir(parents=True)
    voice = {"tool": "pw-play", "at": 1.5}
    log.write_text("".join(json.dumps(entry) + "\n" for entry in ({"tool": "pw-record"}, voice)))
    assert tv.spoken() == [voice]
