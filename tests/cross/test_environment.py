"""The real bridge sees the real components: `components` in its snapshot and the
`component_available` / `component_unavailable` events of contracts.md section 6."""

from __future__ import annotations

ALL = {"glance", "ambient", "assist"}


async def test_the_bridge_reports_each_running_component(television):
    tv = await television.start()
    ha = tv.ha
    assert (await ha.health()) == {"ok": True, "protocol": 1}
    assert {"components", "events", "interruptions"} <= set(ha.snapshot["features"])
    await ha.until(lambda: set(ha.snapshot.get("components", {})) == ALL, 15, "all three components")
    for name, state in ha.snapshot["components"].items():
        assert state["protocol"] == 1 and state["component"] == name
        assert state["state"] == "idle" and isinstance(state["capabilities"], list)


async def test_stopping_and_starting_a_component_is_announced(television):
    tv = await television.start()
    ha = tv.ha
    await ha.until(lambda: set(ha.snapshot.get("components", {})) == ALL, 15, "all three components")
    for name in sorted(ALL):
        await tv.stop(name)
        await ha.until(
            lambda name=name: {"component": name} in ha.named("component_unavailable"),
            15,
            f"component_unavailable for {name}",
        )
        assert name not in ha.snapshot["components"]
        await tv.start_component(name)
        await ha.until(
            lambda name=name: ha.named("component_available").count({"component": name}) >= 2,
            15,
            f"component_available for {name} after it started again",
        )
        assert ha.snapshot["components"][name]["state"] == "idle"


async def test_a_component_started_after_the_bridge_is_announced(television):
    tv = await television.start(components=())
    ha = tv.ha
    assert ha.snapshot.get("components") == {}
    await tv.start_component("glance")
    # The bridge sends the state frame, then the events derived from it.
    await ha.until(lambda: ha.named("component_available"), 15, "component_available")
    assert ha.named("component_available") == [{"component": "glance"}]
    assert ha.snapshot["components"]["glance"]["state"] == "idle"
