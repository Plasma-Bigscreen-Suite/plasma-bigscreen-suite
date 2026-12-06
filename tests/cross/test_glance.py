"""Glance through the real bridge: overlays from Home Assistant and the events they cause
(contracts.md sections 2 and 6)."""

from __future__ import annotations


def notification(title="Washing machine", **options):
    return {
        "content": {"type": "notification", "title": title, "message": "The cycle has finished."},
        **options,
    }


async def test_a_notification_from_home_assistant_is_shown_and_dismissed(television):
    tv = await television.start(components=("glance",))
    ha = tv.ha
    glance = await tv.target("glance")
    result = await ha.command("glance_show", **notification(duration=0))
    overlay_id = result["overlay_id"]
    await glance.wait_state("passive", timeout=5)
    state = await glance.state()
    assert state["active"]["overlay_id"] == overlay_id
    assert state["active"]["content_type"] == "notification"
    shown = await ha.until(lambda: ha.named("overlay_shown"), 10, "overlay_shown")
    assert shown == [
        {
            "overlay_id": overlay_id,
            "key": None,
            "content_type": "notification",
            "presentation": "passive",
            "priority": state["active"]["priority"],
        }
    ]
    assert ha.snapshot["components"]["glance"]["active"]["overlay_id"] == overlay_id
    await ha.command("glance_dismiss", overlay_id=overlay_id)
    await glance.wait_state("idle", timeout=5)
    assert await ha.until(lambda: ha.named("overlay_dismissed"), 10, "overlay_dismissed") == [
        {"overlay_id": overlay_id}
    ]
    assert ha.snapshot["components"]["glance"]["active"] is None


async def test_expanding_and_minimizing_is_announced(television):
    tv = await television.start(components=("glance",))
    ha = tv.ha
    glance = await tv.target("glance")
    overlay_id = (await ha.command("glance_show", **notification(duration=0, expandable=True)))["overlay_id"]
    await glance.wait_state("passive", timeout=5)
    await ha.command("glance_expand", overlay_id=overlay_id)
    await glance.wait_state("fullscreen", timeout=5)
    expanded = await ha.until(lambda: ha.named("overlay_expanded"), 10, "overlay_expanded")
    assert expanded == [{"overlay_id": overlay_id, "presentation": "fullscreen"}]
    await ha.command("glance_minimize", overlay_id=overlay_id)
    await glance.wait_state("passive", timeout=5)
    minimized = await ha.until(lambda: ha.named("overlay_minimized"), 10, "overlay_minimized")
    assert minimized == [{"overlay_id": overlay_id, "presentation": "passive"}]
