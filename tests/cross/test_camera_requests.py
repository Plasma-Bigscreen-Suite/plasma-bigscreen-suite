"""A camera asked for on the television (contracts.md sections 2, 6 and 7): Glance has an entity but
no stream URL, forwards the request through the real bridge's `Requests.Glance`, Home Assistant
answers with signed sources, and the real Glance shows the camera from the camera server.

Home Assistant is the recorded client of support/ha.py, not the integration: the integration's
camera-source code imports Home Assistant itself, which does not run here (see the report)."""

from __future__ import annotations

ENTITY = "camera.front_door"


async def test_a_camera_shown_on_the_television_is_resolved_by_home_assistant(television):
    tv = await television.start(components=("glance",))
    ha = tv.ha
    glance = await tv.target("glance")
    reply = await glance.call("show", content={"type": "camera", "entity": ENTITY}, duration=0)
    assert reply.ok, (reply.code, reply.message)
    assert reply.result == {"overlay_id": None, "forwarded": True}
    request = await ha.until(lambda: ha.named("glance_request"), 10, "glance_request")
    assert len(request) == 1
    assert request[0]["command"] == "show"
    assert request[0]["arguments"]["content"] == {"type": "camera", "entity": ENTITY}
    answered = await ha.until(lambda: ha.answered, 10, "Home Assistant's answer")
    assert isinstance(answered[0]["result"], dict), answered[0]["result"]
    overlay_id = answered[0]["result"]["overlay_id"]
    await glance.wait_state("passive", timeout=5)
    state = await glance.state()
    assert state["active"]["overlay_id"] == overlay_id
    assert state["active"]["content_type"] == "camera"
    assert "authSig" not in str(state) and tv.camera.origin not in str(state)
    await ha.until(lambda: any(seen.signed for seen in tv.camera.requests), 15, "a request at the camera")
    assert all(seen.signed and ENTITY in seen.path for seen in tv.camera.requests)
    shown = await ha.until(lambda: ha.named("overlay_shown"), 10, "overlay_shown")
    assert shown[0]["content_type"] == "camera" and "authSig" not in str(ha.events)


async def test_a_fullscreen_camera_opened_on_the_television_is_resolved(television):
    tv = await television.start(components=("glance",))
    ha = tv.ha
    glance = await tv.target("glance")
    reply = await glance.call("open", experience="camera", params={"entity": ENTITY})
    assert reply.ok and reply.result.get("forwarded") is True, (reply.code, reply.message, reply.result)
    request = await ha.until(lambda: ha.named("glance_request"), 10, "glance_request")
    assert request[0]["command"] == "open"
    assert request[0]["arguments"]["experience"] == "camera"
    await glance.wait_state("fullscreen", timeout=10)
    assert (await glance.state())["experience"] == "camera"
    await ha.until(lambda: any(seen.signed for seen in tv.camera.requests), 15, "a request at the camera")
    assert await ha.until(lambda: ha.named("experience_opened"), 10, "experience_opened") == [
        {"experience": "camera"}
    ]


async def test_without_home_assistant_the_request_is_unavailable(television):
    tv = await television.start(components=("glance",))
    await tv.ha.close()
    tv.ha = None
    glance = await tv.target("glance")
    reply = await glance.call("show", content={"type": "camera", "entity": ENTITY})
    assert not reply.ok and reply.code == "unavailable", (reply.code, reply.message, reply.result)
