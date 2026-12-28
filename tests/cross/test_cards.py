"""Cards across components (contracts.md sections 2, 6 and 7): Home Assistant shows a card through the real
bridge, the real Glance draws it and gets the remote's keys (support/keys.py), and what is chosen on it goes
back through the bridge to Home Assistant.

Home Assistant is the recorded client of support/ha.py. Whether a reference still works is decided by the
rules of support/references.py, which are the integration's own when BIGSCREEN_INTEGRATION names a checkout.
Nothing is played here; the integration's side of a choice is tested in the bridge's repository."""

from __future__ import annotations

import asyncio
import json
import uuid

import pytest

from .support.television import NAMES
from .test_handover import (
    PLAY,
    RELEASE,
    active,
    assert_told,
    gave_back,
    is_release_up_to,
    listed,
    require_takeover,
    taken,
    until,
)
from .test_scenarios import DOOR

TITLES = ("The first film", "The second film", "The third film")
QUIET = 1.0  # seconds in which nothing more may happen
# The last releases without cards: only with these may a test be skipped.
LAST_WITHOUT_CARDS = {"bigscreen-bridge": (0, 15, 1), "plasma-glance": (0, 6, 4)}


def results(refs, expires=60):
    """The card of a lookup, as the integration composes it."""
    rows = zip(TITLES, refs, strict=True)
    items = [{"label": f"{n}. {title}", "ref": ref} for n, (title, ref) in enumerate(rows, 1)]
    card = {"type": "card", "schema": 1, "layout": "list", "title": "Choose one"}
    return {**card, "expires": expires, "items": items}


def require_cards(tv) -> None:
    glance = tv.ha.component("glance")
    offered = {
        "bigscreen-bridge": "cards" in tv.ha.snapshot["features"],
        "plasma-glance": {"cards", "card_select"} <= set(glance.get("features") or []),
    }
    for repository, has_them in offered.items():
        ref = tv.built[repository].ref
        if not has_them and is_release_up_to(tv, repository, LAST_WITHOUT_CARDS[repository]):
            pytest.skip(f"{repository} {ref} has no cards: an older release")
        assert has_them, f"{repository} {ref} has no cards"


async def with_a_remote(tv):
    """The television with the real Glance and its keys."""
    remote = tv.plug_in()
    await tv.start(components=("glance",))
    require_cards(tv)
    return tv.ha, await tv.target("glance"), remote


async def show(tv, refs, times=1, **options):
    """The results card on the screen, once it has the keyboard; its overlay."""
    wanted = {"presentation": "interactive", "duration": 0, "key": "couchloom", **options}
    shown = await tv.ha.command("glance_show", content=results(refs), **wanted)
    await tv.has_the_keyboard(times)
    return shown["overlay_id"]


def requests(ha):
    return [data for data in ha.named("glance_request") if data["command"] == "select"]


def gone(ha, overlay_id):
    return [e["reason"] for e in ha.named("overlay_dismissed") if e["overlay_id"] == overlay_id]


async def test_what_is_chosen_with_the_remote_reaches_home_assistant_once(television):
    ha, glance, remote = await with_a_remote(television)
    refs = ha.look_up(*TITLES)
    overlay = await show(television, refs)
    state = await glance.state()
    assert (state["state"], state["active"]["content_type"]) == ("interactive", "card")
    remote.press("down", "ok", "ok")  # the second press comes too late, or is a part of the first
    await ha.until(lambda: ha.chosen, 5, "the choice")
    await glance.wait_state("idle", timeout=5)
    await asyncio.sleep(QUIET)
    (request,) = requests(ha)
    assert uuid.UUID(request.pop("request_id")).version == 4
    assert request == {"command": "select", "arguments": {"overlay_id": overlay, "ref": refs[1]}}
    assert ha.chosen == [("The second film", None)]
    assert gone(ha, overlay) == ["user"]
    # Only the request itself has the reference.
    told = [frame for frame in ha.events if frame["event"] != "glance_request"]
    everything = json.dumps([told, ha.snapshot, state, await glance.state()])
    assert not any(ref in everything or ref in television.logs() for ref in refs)


@pytest.mark.parametrize("why", ["superseded", "expired"])
async def test_a_reference_that_is_out_of_date_is_refused(television, why):
    """The card is still on the screen, and the choice arrives, but it stands for nothing any more."""
    ha, glance, remote = await with_a_remote(television)
    refs = ha.look_up(*TITLES)
    await show(television, refs)
    if why == "superseded":
        ha.look_up("Something else")
    else:
        ha.now += 300
    remote.press("ok")
    await ha.until(lambda: ha.chosen, 5, "the choice")
    await glance.wait_state("idle", timeout=5)
    await asyncio.sleep(QUIET)
    assert [request["arguments"]["ref"] for request in requests(ha)] == refs[:1]
    assert ha.chosen == [(None, why)]


async def test_new_results_in_the_same_card_replace_the_old_references(television):
    ha, _, remote = await with_a_remote(television)
    overlay = await show(television, ha.look_up(*TITLES))
    newer = ha.look_up(*TITLES)
    again = await ha.command(
        "glance_show", content=results(newer), presentation="interactive", duration=0, key="couchloom"
    )
    assert again["overlay_id"] == overlay
    await asyncio.sleep(0.5)  # nothing tells when the new content is drawn
    remote.press("ok")
    await ha.until(lambda: ha.chosen, 5, "the choice")
    assert ha.chosen == [("The first film", None)]
    assert [request["arguments"]["ref"] for request in requests(ha)] == newer[:1]


async def test_a_card_goes_when_its_references_expire_and_nothing_can_be_chosen(television):
    ha, glance, remote = await with_a_remote(television)
    refs = ha.look_up(*TITLES)
    content = results(refs, expires=5)
    shown = await ha.command("glance_show", content=content, presentation="interactive", duration=0)
    await television.has_the_keyboard()
    await glance.wait_state("idle", timeout=8)
    remote.press("ok")
    await asyncio.sleep(QUIET)
    assert requests(ha) == [] and ha.chosen == []
    assert gone(ha, shown["overlay_id"]) == ["timeout"]
    # The same key does choose on the next card, so it was not a dead keyboard that chose nothing.
    newer = ha.look_up(*TITLES)
    await show(television, newer, 2)
    remote.press("ok")
    await ha.until(lambda: ha.chosen, 5, "the choice")
    assert ha.chosen == [("The first film", None)]
    assert [request["arguments"]["ref"] for request in requests(ha)] == newer[:1]


async def test_without_a_client_the_card_stays_and_the_next_press_is_a_new_choice(television):
    tv = television
    ha, glance, remote = await with_a_remote(tv)
    refs = ha.look_up(*TITLES)
    overlay = await show(tv, refs)
    await ha.close()
    remote.press("ok")
    log = tv.processes["glance"].log
    await until(lambda: "a choice on a card was" in log.read_text(), 5, "the bridge's answer to Glance")
    assert "a choice on a card was unavailable" in log.read_text().replace('"', "")
    await asyncio.sleep(QUIET)
    state = await glance.state()
    assert (state["state"], state["active"]["overlay_id"]) == ("interactive", overlay)

    ha.session = None  # it comes back, with what it had looked up
    await ha.connect()
    remote.press("ok")
    await ha.until(lambda: ha.chosen, 5, "the choice")
    await glance.wait_state("idle", timeout=5)
    assert ha.chosen == [("The first film", None)] and len(requests(ha)) == 1


@pytest.mark.parametrize("status", ["Playing", "Paused"])
async def test_a_doorbell_over_a_chosen_profile_returns_to_it_and_then_to_the_film(television, status):
    """A card that a person asked for by choosing, a doorbell over it, and Back twice: the film goes on once,
    and only if it played."""
    tv = television
    ha, glance, remote = await with_a_remote(tv)
    await require_takeover(tv, ("glance",))
    film, calls = await tv.film(status), await tv.bridge_calls()
    await show(tv, ha.look_up(*TITLES))
    remote.press("ok")
    await ha.until(lambda: ha.chosen, 5, "the choice")
    assert ha.chosen == [("The first film", None)]
    await gave_back(calls, "glance")  # the guard of the results card
    assert film.commands == []

    full = {"presentation": "fullscreen", "duration": 0}
    profile = {"type": "sensor", "title": "Profile", "items": [{"label": "Name", "value": "Someone"}]}
    below = (await ha.command("glance_show", content=profile, priority=50, **full))["overlay_id"]
    await taken(calls, "glance", 2)
    await tv.has_the_keyboard(2)
    doorbell = {"type": "camera", "entity": DOOR, "sources": ha.sources(DOOR)}
    above = (await ha.command("glance_show", content=doorbell, priority=90, **full))["overlay_id"]
    await until(lambda: active(glance, above), 5, "the doorbell")
    await asyncio.sleep(0.5)
    remote.press("back")
    await until(lambda: active(glance, below), 5, "the profile again")
    await assert_told(film, RELEASE)
    remote.press("back")
    await glance.wait_state("idle", timeout=5)
    await gave_back(calls, "glance", 2)
    await assert_told(film, RELEASE, *([PLAY] if status == "Playing" else []))
    assert [call.member for call in calls.begun("glance")] == ["Guard", "Begin"]
    assert len(calls.ended("glance")) == 2 and await listed(tv) == []
    assert await tv.owned(NAMES["glance"])
