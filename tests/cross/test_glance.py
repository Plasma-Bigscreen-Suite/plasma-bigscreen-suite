"""Glance through the real bridge: overlays from Home Assistant and the events they cause
(contracts.md sections 2 and 6)."""

from __future__ import annotations


def notification(title="Washing machine", **options):
    return {
        "content": {"type": "notification", "title": title, "message": "The cycle has finished."},
        **options,
    }


def overlay_event(ha, overlay_id, presentation, priority=None):
    """What an overlay event carries (contracts.md section 6); `priority` for `overlay_shown` of an
    overlay that stays until dismissed. A bridge with `overlay_lifecycle` names the overlay in full
    in every event; an older one only in `overlay_shown`."""
    event = {"overlay_id": overlay_id, "presentation": presentation}
    named = {"key": None, "content_type": "notification"}
    if "overlay_lifecycle" in ha.snapshot["features"]:
        event |= named | {"camera": None, "experience": None}
        return event if priority is None else event | {"priority": priority, "expires_at": None}
    return event if priority is None else event | named | {"priority": priority}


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
    assert shown == [overlay_event(ha, overlay_id, "passive", priority=state["active"]["priority"])]
    assert ha.snapshot["components"]["glance"]["active"]["overlay_id"] == overlay_id
    await ha.command("glance_dismiss", overlay_id=overlay_id)
    await glance.wait_state("idle", timeout=5)
    dismissed = await ha.until(lambda: ha.named("overlay_dismissed"), 10, "overlay_dismissed")
    if "overlay_lifecycle" in ha.snapshot["features"]:
        # `unknown` from a Glance that gives no reasons (section 6).
        assert [event.pop("reason") for event in dismissed] in (["command"], ["unknown"])
        assert dismissed == [overlay_event(ha, overlay_id, "passive")]
    else:
        assert dismissed == [{"overlay_id": overlay_id}]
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
    assert expanded == [overlay_event(ha, overlay_id, "fullscreen")]
    await ha.command("glance_minimize", overlay_id=overlay_id)
    await glance.wait_state("passive", timeout=5)
    minimized = await ha.until(lambda: ha.named("overlay_minimized"), 10, "overlay_minimized")
    assert minimized == [overlay_event(ha, overlay_id, "passive")]
