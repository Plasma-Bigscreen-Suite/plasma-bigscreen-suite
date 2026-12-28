import asyncio
import json

import pytest
from dbus_next import MessageType
from dbus_next.errors import DBusError

from bigscreen_contract import spec
from bigscreen_contract.fakes.bridge import (
    BUSY,
    INVALID_ARGS,
    INVALID_OWNER,
    UNKNOWN_METHOD,
    UNKNOWN_OWNER,
    FakeBridge,
)
from bigscreen_contract.fakes.glance import GlanceModel
from bigscreen_contract.fakes.mpris import FakePlayer
from bigscreen_contract.fakes.screensaver import FakeScreenSaver
from bigscreen_contract.fakes.service import BRIDGE, BRIDGE_PATH, BridgePorts, NameTaken

from .kit import ORIGIN, fake_target, make
from .support import dbus_call, execute, get_property, watch


@pytest.fixture
async def client(private_bus):
    bus = await private_bus.connect()
    yield bus
    bus.disconnect()


@pytest.fixture
async def bridge(connection):
    return await FakeBridge(connection).start()


async def interruptions(client, member, signature="", body=()):
    return await dbus_call(client, BRIDGE, BRIDGE_PATH, f"{BRIDGE}.Interruptions", member, signature, body)


async def test_begin_needs_the_owner_on_the_bus(bridge, client):
    reply = await interruptions(client, "Begin", "ss", ["glance", "x"])
    assert reply.message_type == MessageType.ERROR and reply.error_name == UNKNOWN_OWNER
    for member in ("Begin", "Guard"):
        reply = await interruptions(client, member, "ss", ["nobody", "x"])
        assert reply.error_name == INVALID_OWNER
    assert bridge.interruptions == {}


@pytest.mark.parametrize("member, options", [("Begin", []), ("Begin", ["{}"]), ("Guard", [])])
async def test_a_reason_is_at_most_128_characters(bridge, client, member, options):
    await client.request_name("org.bigscreen.Glance")
    signature = "ss" + "s" * len(options)
    reply = await interruptions(client, member, signature, ["glance", "x" * 129, *options])
    assert reply.error_name == INVALID_ARGS and bridge.interruptions == {}
    reply = await interruptions(client, member, signature, ["glance", "x" * 128, *options])
    assert reply.message_type == MessageType.METHOD_RETURN and len(bridge.interruptions) == 1


@pytest.mark.parametrize("member", ["Begin", "Guard"])
async def test_a_reason_loses_its_control_characters(bridge, client, member):
    await client.request_name("org.bigscreen.Glance")
    await interruptions(client, member, "ss", ["glance", "a\n\x1b\x7freason \u00e9"])
    (listed,) = json.loads((await interruptions(client, "List")).body[0])
    assert listed["reason"] == "areason \u00e9"
    too_long = await interruptions(client, member, "ss", ["glance", "x" * 128 + "\n"])
    assert too_long.error_name == INVALID_ARGS, "the length counts before they are removed"


async def test_begin_guard_end_list_and_hooks(bridge, client):
    await client.request_name("org.bigscreen.Glance")
    seen = []

    async def hook(call):
        seen.append(call.member)
        return "observed"

    bridge.on_begin = hook
    bridge.on_end = hook
    begin = (await interruptions(client, "Begin", "ss", ["glance", "doorbell"])).body[0]
    guard = (await interruptions(client, "Guard", "ss", ["glance", "controls"])).body[0]
    listed = json.loads((await interruptions(client, "List")).body[0])
    assert [i["id"] for i in listed] == [begin, guard] and listed[0]["owner"] == "glance"
    await interruptions(client, "End", "s", [begin])
    await interruptions(client, "End", "s", ["unknown"])  # silent
    assert seen == ["Begin", "Guard", "End", "End"]
    assert [c.member for c in bridge.calls] == ["Begin", "Guard", "End", "End"]
    assert bridge.calls[0].observed == "observed" and bridge.calls[0].arguments == ("glance", "doorbell")
    assert list(bridge.interruptions) == [guard]


async def test_an_owner_leaving_ends_its_interruptions(bridge, private_bus):
    owner = await private_bus.connect()
    await owner.request_name("org.bigscreen.Assist")
    await interruptions(owner, "Begin", "ss", ["assist", "listening"])
    other = await private_bus.connect()
    await other.request_name("org.example.Other")
    other.disconnect()
    owner.disconnect()
    for _ in range(100):
        if not bridge.interruptions:
            break
        await asyncio.sleep(0.02)
    assert not bridge.interruptions and bridge.calls[-1].observed == "owner left the bus"


async def test_begin_and_end_with_options(bridge, client):
    await client.request_name("org.bigscreen.Cast")
    bridge.sound = [{"player": "app:stremio", "app": "stremio", "released": True}]
    options = '{"release_audio": true, "resume": false}'
    begun = json.loads((await interruptions(client, "Begin", "sss", ["cast", "mirror", options])).body[0])
    assert begun["players"] == bridge.sound
    plain = json.loads((await interruptions(client, "Begin", "sss", ["cast", "music", "{}"])).body[0])
    assert set(plain) == {"interruption_id"}
    listed = json.loads((await interruptions(client, "List")).body[0])
    common = {"owner": "cast", "players": []}
    assert listed == [
        {
            "id": begun["interruption_id"],
            "reason": "mirror",
            "resume": False,
            "release_audio": True,
            "released": {"app:stremio": True},
            **common,
        },
        {"id": plain["interruption_id"], "reason": "music", **common},
    ]
    await interruptions(client, "End", "ss", [begun["interruption_id"], '{"resume": true}'])
    await interruptions(client, "End", "ss", [plain["interruption_id"], "{}"])
    assert bridge.interruptions == {}
    assert [(c.member, c.options) for c in bridge.calls] == [
        ("Begin", {"release_audio": True, "resume": False}),
        ("Begin", {}),
        ("End", {"resume": True}),
        ("End", {}),
    ]
    assert bridge.calls[2].arguments == (begun["interruption_id"],)
    assert bridge.ended == [(begun["interruption_id"], True), (plain["interruption_id"], None)]


@pytest.mark.parametrize("resume, options", [(False, '{"resume": false}'), (None, "{}")])
async def test_a_vanished_owner_leaves_what_begin_said(bridge, private_bus, client, resume, options):
    cast = await private_bus.connect()
    await cast.request_name("org.bigscreen.Cast")
    reply = await interruptions(client, "Begin", "sss", ["cast", "mirror", options])
    cast.disconnect()
    for _ in range(100):
        if bridge.ended:
            break
        await asyncio.sleep(0.02)
    assert bridge.ended == [(json.loads(reply.body[0])["interruption_id"], resume)]


@pytest.mark.parametrize(
    "member, options",
    [
        ("Begin", "nope"),
        ("Begin", "[]"),
        ("Begin", '{"resume": null}'),
        ("Begin", '{"later": true}'),
        ("End", '{"release_audio": true}'),
        ("End", " " * 16385),
    ],
)
async def test_options_the_contract_does_not_know_are_refused(bridge, client, member, options):
    await client.request_name("org.bigscreen.Cast")
    body = ["cast", "mirror", options] if member == "Begin" else ["fake-1", options]
    reply = await interruptions(client, member, "s" * len(body), body)
    assert reply.error_name == INVALID_ARGS and bridge.calls == [] and bridge.interruptions == {}


@pytest.mark.parametrize(
    "known, options, error",
    [
        ({"release_audio"}, '{"release_audio": true}', None),
        ({"release_audio"}, '{"release_audio": true, "resume": false}', INVALID_ARGS),
        (None, "{}", UNKNOWN_METHOD),
    ],
)
async def test_an_older_bridge(bridge, client, known, options, error):
    bridge.begin_options = known
    await client.request_name("org.bigscreen.Cast")
    reply = await interruptions(client, "Begin", "sss", ["cast", "mirror", options])
    assert reply.error_name == error
    assert bool(bridge.interruptions) == (error is None)
    if known is None:
        assert (await interruptions(client, "End", "ss", ["x", "{}"])).error_name == UNKNOWN_METHOD
        assert (await interruptions(client, "Begin", "ss", ["cast", "mirror"])).body == ["fake-1"]


async def test_couchloom_cast_guards_while_its_name_is_on_the_bus(bridge, private_bus):
    cast = await private_bus.connect()
    reply = await interruptions(cast, "Guard", "ss", ["cast", "surface incoming_cast"])
    assert reply.error_name == UNKNOWN_OWNER
    await cast.request_name("org.bigscreen.Cast")
    guard = (await interruptions(cast, "Guard", "ss", ["cast", "surface incoming_cast"])).body[0]
    assert bridge.interruptions[guard].owner == "cast" and bridge.interruptions[guard].kind == "guard"
    cast.disconnect()
    for _ in range(100):
        if not bridge.interruptions:
            break
        await asyncio.sleep(0.02)
    assert not bridge.interruptions


@pytest.mark.parametrize(
    "request_, code",
    [
        (
            {
                "request_id": "r",
                "command": "show",
                "arguments": {"content": {"type": "camera", "entity": "camera.a"}},
            },
            None,
        ),
        (
            {
                "request_id": "r",
                "command": "open",
                "arguments": {"experience": "camera", "params": {"entity": "camera.a"}},
            },
            None,
        ),
        (
            {
                "request_id": "r",
                "command": "show",
                "arguments": {"content": {"type": "camera", "entity": "camera.a", "sources": []}},
            },
            "invalid_request",
        ),
        (
            {"request_id": "r", "command": "show", "arguments": {"content": {"type": "image", "url": "x"}}},
            "invalid_request",
        ),
        (
            {"request_id": "r", "command": "open", "arguments": {"experience": "tv-controls"}},
            "invalid_request",
        ),
        ({"request_id": "r", "command": "dismiss", "arguments": {}}, "invalid_request"),
        ({"request_id": "r", "command": "show", "arguments": []}, "invalid_request"),
        ({"request_id": "r", "command": "select", "arguments": {"overlay_id": "o-1", "ref": "a" * 22}}, None),
        (
            {"request_id": "r", "command": "select", "arguments": {"overlay_id": "o-1", "ref": "a" * 21}},
            "invalid_request",
        ),
        ({"request_id": "r", "command": "select", "arguments": {"ref": "a" * 22}}, "invalid_request"),
        (
            {
                "request_id": "r",
                "command": "select",
                "arguments": {"overlay_id": "o-1", "ref": "a" * 22, "url": "x"},
            },
            "invalid_request",
        ),
        ({"command": "show"}, "invalid_request"),
        ("not json", "invalid_request"),
    ],
)
async def test_glance_requests(bridge, client, request_, code):
    ports = BridgePorts(client)
    if isinstance(request_, str):
        reply = await dbus_call(client, BRIDGE, BRIDGE_PATH, f"{BRIDGE}.Requests", "Glance", "s", [request_])
        reply = json.loads(reply.body[0])
    else:
        reply = await ports.glance(request_)
    if code is None:
        assert reply == {"id": "r", "ok": True, "result": {"delivered": True}} and bridge.requests == [
            request_
        ]
    else:
        assert reply["error"]["code"] == code and bridge.requests == []


async def test_a_selection_from_a_glance_without_card_select_is_unsupported(bridge, client):
    bridge.card_select = False
    arguments = {"overlay_id": "o-1", "ref": "a" * 22}
    request = {"request_id": "r", "command": "select", "arguments": arguments}
    assert (await BridgePorts(client).glance(request))["error"]["code"] == "unsupported"
    assert bridge.requests == []


@pytest.mark.parametrize(
    "state, change, code",
    [
        ({}, {}, None),
        ({"features": ["card_select"]}, {}, "unsupported"),
        ({"features": None}, {}, "unsupported"),
        ({"card_schema": None}, {}, "unsupported"),
        ({"card_layouts": ["list"]}, {}, "unsupported"),
        ({"card_layouts": None}, {}, "unsupported"),
        ({"card_layouts": ["text", "timeline"]}, {"layout": "timeline"}, "unsupported"),
        ({}, {"schema": 2}, "unsupported"),
        ({}, {"title": ""}, "invalid_request"),
        ({}, {"layout": 5}, "invalid_request"),
        ({"features": []}, {"title": ""}, "unsupported"),
        ({"features": []}, {"schema": "1"}, "invalid_request"),
        ({"features": []}, {"layout": "No name"}, "invalid_request"),
        ({"card_schema": None}, {"layout": "a" * 65}, "invalid_request"),
        ({"features": []}, {"schema": 2, "layout": 5}, "unsupported"),
    ],
)
async def test_a_card_is_forwarded_only_to_a_glance_that_admits_it(bridge, state, change, code):
    glance = {"features": ["cards"], "card_schema": 1, "card_layouts": list(spec.CARD_LAYOUTS), **state}
    content = {**spec.CARD_EXAMPLES["text"], **change}
    assert bridge.forward_card(content, glance) == code
    assert bridge.forwarded == ([content] if code is None else [])


async def test_glance_request_without_home_assistant(bridge, client):
    bridge.connected = False
    request = {
        "request_id": "r",
        "command": "show",
        "arguments": {"content": {"type": "camera", "entity": "camera.a"}},
    }
    assert (await BridgePorts(client).glance(request))["error"]["code"] == "unavailable"


async def test_a_reply_that_is_not_an_object(client):
    from dbus_next.service import ServiceInterface, method

    class Odd(ServiceInterface):
        def __init__(self):
            super().__init__(f"{BRIDGE}.Requests")

        @method()
        def Glance(self, request: "s") -> "s":
            return "[]" if "list" in request else "nope"

    client.export(BRIDGE_PATH, Odd())
    await client.request_name(BRIDGE)
    ports = BridgePorts(client)
    assert await ports.glance({"list": 1}) is None
    assert await ports.glance({"x": 1}) is None


async def test_bridge_stop_and_name_taken(bridge, private_bus, client):
    with pytest.raises(NameTaken):
        await FakeBridge(client).start()
    await bridge.stop()
    assert not bridge.running
    again = await FakeBridge(client).start()
    assert again.running


async def test_screensaver_signal_and_both_paths(connection, client):
    saver = await FakeScreenSaver(connection).start()
    seen_old = await watch(client, "/ScreenSaver")
    seen_new = await watch(client, "/org/freedesktop/ScreenSaver")
    for path in ("/ScreenSaver", "/org/freedesktop/ScreenSaver"):
        reply = await dbus_call(
            client, "org.freedesktop.ScreenSaver", path, "org.freedesktop.ScreenSaver", "GetActive"
        )
        assert reply.body == [False]
    saver.set_active(True)
    saver.set_active(True)
    await asyncio.sleep(0.1)
    assert seen_new == seen_old == [("ActiveChanged", [True])]
    with pytest.raises(NameTaken):
        await FakeScreenSaver(client).start()


async def test_player(connection, client):
    player = await FakePlayer(connection, "fake", status="Playing").start()
    name, path, iface = player.bus_name, "/org/mpris/MediaPlayer2", "org.mpris.MediaPlayer2.Player"
    signals = await watch(client, path)
    assert await get_property(client, name, path, iface, "PlaybackStatus") == "Playing"
    assert await get_property(client, name, path, "org.mpris.MediaPlayer2", "Identity") == "fake"
    metadata = await get_property(client, name, path, iface, "Metadata")
    assert metadata["xesam:title"].value == "track-1"
    for prop in ("CanPause", "CanPlay", "CanControl"):
        assert await get_property(client, name, path, iface, prop) is True
    for member, status in (
        ("Pause", "Paused"),
        ("PlayPause", "Playing"),
        ("PlayPause", "Paused"),
        ("Play", "Playing"),
        ("Stop", "Stopped"),
    ):
        await dbus_call(client, name, path, iface, member)
        assert player.status == status
    player.set_track("track-2")
    await asyncio.sleep(0.1)
    assert player.calls == ["Pause", "PlayPause", "PlayPause", "Play", "Stop"]
    assert [m for m, _ in signals].count("PropertiesChanged") == 6


# --- taking the sound: the shared interface of section 5 ------------------------------------------

ASKED = {"release_audio": True, "resume": True}
TIMER = {"ends_at": 4_000_000_000, "duration": 600}


@pytest.fixture
async def glance_ports(client):
    await client.request_name("org.bigscreen.Glance")
    return BridgePorts(client)


async def test_take_and_end(bridge, glance_ports):
    held = await glance_ports.take("glance", "glance_fullscreen")
    (begin,) = bridge.calls
    assert (begin.member, begin.arguments) == ("Begin", ("glance", "glance_fullscreen"))
    assert begin.options == ASKED and begin.id == held and begin.time <= begin.replied
    await glance_ports.end(held)
    assert [c.member for c in bridge.calls] == ["Begin", "End"] and bridge.interruptions == {}
    assert bridge.calls[1].replied >= bridge.calls[1].time and bridge.calls[1].id == held


@pytest.mark.parametrize(
    "known, asked", [({"release_audio"}, {"release_audio": True}), (None, None)], ids=["0.14", "0.13"]
)
async def test_take_from_an_older_bridge(bridge, glance_ports, known, asked):
    bridge.begin_options = known
    held = await glance_ports.take("glance", "glance_fullscreen")
    assert held in bridge.interruptions
    assert [(c.member, c.options) for c in bridge.calls] == [("Begin", asked)]


@pytest.mark.parametrize(
    "released, output",
    [
        ([], "free"),
        ([True, True], "free"),
        ([True, None], "unknown"),
        ([None, False, True], "busy"),
    ],
)
async def test_the_output_a_take_tells(bridge, glance_ports, released, output):
    bridge.sound = [{"player": f"p{n}", "app": None, "released": r} for n, r in enumerate(released)]
    await glance_ports.take("glance", "glance_fullscreen")
    assert glance_ports.output == output
    bridge.begin_options = None  # an older bridge says nothing about the output
    await glance_ports.take("glance", "glance_fullscreen")
    assert glance_ports.output == "unknown"


async def test_a_take_without_an_answer_is_not_repeated_and_leaves_nothing_behind(
    bridge, glance_ports, client, monkeypatch
):
    monkeypatch.setattr("bigscreen_contract.fakes.service.TAKE_TIMEOUT", 0.1)
    await client.request_name("org.bigscreen.Assist")
    kept = await glance_ports.guard("glance", "glance_interactive")
    other = await BridgePorts(client).guard("assist", "assist_speech")

    async def late(_call):  # started, and answered too late
        await asyncio.sleep(0.3)

    bridge.on_begin = late
    assert await glance_ports.take("glance", "glance_fullscreen") is None
    assert [c.member for c in bridge.calls] == ["Guard", "Guard", "Begin"] and bridge.lists == []
    await asyncio.sleep(0.4)
    assert set(bridge.interruptions) == {kept, other} and bridge.lists == []
    assert [c.member for c in bridge.calls[3:]] == ["End"]


@pytest.fixture
def slow(bridge, monkeypatch):
    """The bridge starts each interruption at once and answers when the event is set."""
    monkeypatch.setattr("bigscreen_contract.fakes.service.TAKE_TIMEOUT", 0.1)
    answer = asyncio.Event()

    async def wait(_call):
        await answer.wait()

    bridge.on_reply = wait
    return answer


def ends(bridge):
    return [c.id for c in bridge.calls if c.member == "End"]


async def test_a_late_reply_is_adopted_while_what_asked_is_active(bridge, glance_ports, slow):
    bridge.sound = [{"player": "p", "app": None, "released": False}]
    adopted = []
    late = lambda interruption: not adopted.append(interruption)  # noqa: E731
    assert await glance_ports.take("glance", "x", adopt=late) is None and glance_ports.held == set()
    assert await glance_ports.reconcile("glance") is False and bridge.lists == []
    slow.set()
    await asyncio.sleep(0.1)
    assert adopted == list(bridge.interruptions) and glance_ports.output == "busy"
    await glance_ports.end(adopted[0])
    assert bridge.lists == [] and ends(bridge) == adopted
    await glance_ports.released()  # tries the reconciling again that was refused above
    assert len(bridge.lists) == 1 and ends(bridge) == adopted


async def test_the_end_of_what_asked_lists_at_once_and_a_later_reply_ends_nothing_twice(
    bridge, glance_ports, slow
):
    await glance_ports.take("glance", "x", adopt=lambda _late: True)
    (started,) = bridge.interruptions
    await glance_ports.released()
    assert len(bridge.lists) == 1 and ends(bridge) == [started]
    slow.set()
    await asyncio.sleep(0.1)
    assert ends(bridge) == [started] and glance_ports.held == set()
    await glance_ports.released()  # nothing is late any more
    assert len(bridge.lists) == 1


async def test_no_id_is_ended_twice_until_another_bridge_comes(bridge, glance_ports, client, private_bus):
    async def fails(_call):
        raise RuntimeError("the End failed")

    held = await glance_ports.take("glance", "x")
    bridge.on_end = fails
    await glance_ports.end(held)
    assert held in bridge.interruptions
    await glance_ports.reconcile("glance")  # the list still has it
    await glance_ports.end(held)
    assert ends(bridge) == [held]
    await bridge.stop()
    other = await private_bus.connect()
    restarted = await FakeBridge(other).start()
    again = await glance_ports.take("glance", "x")
    assert again == held  # the ids of a new bridge are its own
    await glance_ports.end(again)
    assert ends(restarted) == [again]
    await restarted.stop()
    other.disconnect()
    await bridge.start()


@pytest.mark.parametrize("known", [{"release_audio"}, None])
async def test_the_older_form_is_not_sent_for_what_is_no_longer_wanted(bridge, glance_ports, known):
    bridge.begin_options = known
    assert await glance_ports.take("glance", "x", wanted=lambda: False) is None
    assert bridge.calls == [] and bridge.lists == []


@pytest.mark.parametrize("reply", ["error", "nonsense"])
async def test_a_late_reply_without_an_id_leaves_the_list_to_the_end(bridge, glance_ports, slow, reply):
    async def fails(_call):
        await slow.wait()
        raise RuntimeError("no")

    async def names_nothing(call):
        await slow.wait()
        bridge.interruptions[call.id].id = None

    bridge.on_reply = fails if reply == "error" else names_nothing
    await glance_ports.take("glance", "x", adopt=lambda _late: True)
    slow.set()
    await asyncio.sleep(0.1)
    (started,) = bridge.interruptions
    bridge.interruptions[started].id = started
    assert ends(bridge) == [] and bridge.lists == []
    await glance_ports.released()
    assert ends(bridge) == [started]


@pytest.mark.parametrize("answers", [True, False])
async def test_an_expanded_overlay_keeps_its_guard_until_a_late_reply(
    bridge, client, private_bus, slow, answers
):
    from bigscreen_contract.fakes.service import build, serve

    slow.set()
    bus = await private_bus.connect()
    served = await serve(bus, build("glance", bus))
    content = {"type": "notification", "title": "x"}
    show = {"id": "1", "command": "show", "content": content, "presentation": "interactive", "duration": 0}
    await execute(client, spec.GLANCE, show)
    (guard,) = bridge.interruptions
    slow.clear()
    assert (await execute(client, spec.GLANCE, {"id": "2", "command": "expand"}))["ok"]
    assert served.model.state == "fullscreen" and ends(bridge) == []
    (taken,) = bridge.interruptions.keys() - {guard}
    if answers:
        slow.set()
        await asyncio.sleep(0.2)
        assert ends(bridge) == [guard]
    await execute(client, spec.GLANCE, {"id": "3", "command": "dismiss"})
    slow.set()
    await asyncio.sleep(0.2)
    assert ends(bridge) == [guard, taken]
    await served.close()
    bus.disconnect()


@pytest.mark.parametrize("answers", [True, False])
async def test_ambient_says_nothing_is_held_after_the_deadline(bridge, client, private_bus, slow, answers):
    from bigscreen_contract.fakes.service import build, serve

    bus = await private_bus.connect()
    served = await serve(bus, build("ambient", bus))
    await execute(client, spec.AMBIENT, {"id": "1", "command": "start"})
    assert served.model.state == "active" and served.model.get_state()["sound"] is None
    if answers:
        slow.set()
        await asyncio.sleep(0.1)
        assert served.model.get_state()["sound"] == "free"
    await execute(client, spec.AMBIENT, {"id": "2", "command": "stop"})
    assert served.model.get_state()["sound"] is None and len(ends(bridge)) == 1
    slow.set()
    await served.close()
    bus.disconnect()


@pytest.mark.parametrize(
    "key, start, stop",
    [
        ("glance", {"command": "open", "experience": "timer", "params": TIMER}, "dismiss"),
        ("ambient", {"command": "start"}, "stop"),
        ("assist", {"command": "activate"}, "cancel"),
    ],
)
async def test_a_stop_before_the_deadline_lists_when_it_has_passed(
    bridge, client, private_bus, slow, monkeypatch, key, start, stop
):
    from bigscreen_contract.fakes.service import build, serve

    monkeypatch.setattr("bigscreen_contract.fakes.service.TAKE_TIMEOUT", 0.5)
    bus = await private_bus.connect()
    served = await serve(bus, build(key, bus))
    bridge.lists.clear()  # the one of its start
    starting = asyncio.create_task(execute(client, served.model.spec, {"id": "1", **start}))
    await asyncio.sleep(0.2)
    assert (await execute(client, served.model.spec, {"id": "2", "command": stop}))["ok"]
    assert bridge.lists == []
    await starting
    assert len(bridge.lists) == 1 and len(ends(bridge)) == 1
    slow.set()
    await asyncio.sleep(0.1)
    assert len(ends(bridge)) == 1 and served.model.state == "idle"
    await served.close()
    bus.disconnect()


async def test_a_take_with_another_error_is_not_repeated(bridge, client):
    ports = BridgePorts(client)
    assert await ports.take("glance", "glance_fullscreen") is None  # the name is not on the bus
    assert [c.member for c in bridge.calls] == ["Begin"] and bridge.calls[0].replied is None


@pytest.mark.parametrize("known", [{"release_audio", "resume"}, {"release_audio"}, None])
async def test_an_unclear_error_waits_for_the_end_of_what_asked(bridge, glance_ports, known):
    async def fails(_call):
        raise DBusError("org.freedesktop.DBus.Error.NoReply", "lost")

    bridge.begin_options, bridge.on_reply = known, fails
    assert await glance_ports.take("glance", "x", adopt=lambda _late: True) is None
    (started,) = bridge.interruptions
    assert bridge.lists == [] and await glance_ports.reconcile("glance") is False
    await glance_ports.released()
    assert len(bridge.lists) == 1 and ends(bridge) == [started]


async def test_a_full_bridge_answers_busy(bridge, client):
    await client.request_name("org.bigscreen.Glance")
    assert bridge.limit == 64
    bridge.limit = 1
    held = (await interruptions(client, "Begin", "ss", ["glance", "x"])).body[0]
    options = '{"release_audio": true}'
    for member, body in (
        ("Begin", ["glance", "x"]),
        ("Begin", ["glance", "x", options]),
        ("Guard", ["glance", "x"]),
    ):
        reply = await interruptions(client, member, "s" * len(body), body)
        assert reply.message_type == MessageType.ERROR and reply.error_name == BUSY
    assert (await interruptions(client, "Begin", "ss", ["nobody", "x"])).error_name == INVALID_OWNER
    assert list(bridge.interruptions) == [held] and bridge.calls[1].replied is None
    await interruptions(client, "End", "s", [held])
    assert (await interruptions(client, "Guard", "ss", ["glance", "x"])).body[0] in bridge.interruptions


@pytest.mark.parametrize("known", [{"release_audio", "resume"}, {"release_audio"}, None])
async def test_a_take_answered_busy_is_no_hold_and_is_neither_repeated_nor_reconciled(
    bridge, glance_ports, client, known
):
    stray = await BridgePorts(client).guard("glance", "before")  # a reconciling would end it
    bridge.begin_options, bridge.limit = known, 1
    assert await glance_ports.take("glance", "glance_fullscreen") is None
    assert [c.member for c in bridge.calls] == ["Guard", "Begin"]
    assert list(bridge.interruptions) == [stray]
    assert glance_ports.held == set() and glance_ports.owed is None


async def test_a_guard_answered_busy_is_no_hold_and_is_neither_repeated_nor_reconciled(
    bridge, glance_ports, client
):
    stray = await BridgePorts(client).guard("glance", "before")
    bridge.limit = 1
    assert await glance_ports.guard("glance", "glance_interactive") is None
    assert [c.member for c in bridge.calls] == ["Guard", "Guard"]
    assert list(bridge.interruptions) == [stray] and glance_ports.held == set()


@pytest.mark.parametrize(
    "key, start, stop, shown",
    [
        (
            "glance",
            {
                "command": "show",
                "content": {"type": "notification", "title": "x"},
                "presentation": "fullscreen",
            },
            "dismiss",
            "fullscreen",
        ),
        ("ambient", {"command": "start"}, "stop", "active"),
        ("assist", {"command": "activate"}, "cancel", "listening"),
    ],
)
async def test_a_component_goes_on_when_the_bridge_is_busy(
    bridge, private_bus, client, key, start, stop, shown
):
    from bigscreen_contract.fakes.service import build, serve

    bridge.limit = 0
    bus = await private_bus.connect()
    served = await serve(bus, build(key, bus))
    assert (await execute(client, served.model.spec, {"id": "1", **start}))["ok"]
    assert served.model.state == shown
    assert (await execute(client, served.model.spec, {"id": "2", "command": stop}))["ok"]
    assert served.model.state == "idle" and [c.member for c in bridge.calls] == ["Begin"]
    await served.close()
    bus.disconnect()


@pytest.mark.parametrize("answer", ["nope", "[]", "{}"])
async def test_an_answer_that_is_not_understood_is_no_hold(client, connection, answer):
    from dbus_next.service import ServiceInterface, method

    class Odd(ServiceInterface):
        def __init__(self):
            super().__init__(f"{BRIDGE}.Interruptions")

        @method()
        def Begin(self, owner: "s", reason: "s", options: "s") -> "s":
            return answer

        @method()
        def List(self) -> "s":
            return "nope"

    connection.export(BRIDGE_PATH, Odd())
    await connection.request_name(BRIDGE)
    ports = BridgePorts(client)
    assert await ports.take("glance", "x") is None and ports.owed is None
    await ports.released()
    assert ports.owed == "glance"  # the list was not understood either: again at the next end


@pytest.mark.parametrize("asks", ["take", "guard"])
@pytest.mark.parametrize("busy", [False, True])
async def test_a_list_that_fails_is_tried_again_only_when_what_is_shown_ends(bridge, client, asks, busy):
    ports = BridgePorts(client)
    await client.request_name("org.bigscreen.Glance")
    stray = await BridgePorts(client).guard("glance", "before")
    await bridge.stop()
    assert await ports.reconcile("glance") is False
    await bridge.start()
    bridge.limit = 1 if busy else 64
    held = await getattr(ports, asks)("glance", "x")
    assert (held is None) is busy
    assert bridge.lists == [] and stray in bridge.interruptions  # the film stays paused under it
    if held:
        await ports.end(held)
    await ports.released()
    assert len(bridge.lists) == 1 and bridge.interruptions == {} and ports.owed is None


async def test_nothing_is_reconciled_while_an_own_call_is_unanswered(bridge, client):
    ports = BridgePorts(client)
    await client.request_name("org.bigscreen.Glance")
    asked, answer = asyncio.Event(), asyncio.Event()

    async def wait(_call):
        asked.set()
        await answer.wait()

    stray = await BridgePorts(client).guard("glance", "before")
    bridge.on_begin = wait
    guarding = asyncio.create_task(ports.guard("glance", "glance_interactive"))
    await asked.wait()
    assert await ports.reconcile("glance") is False and stray in bridge.interruptions
    answer.set()
    held = await guarding
    await ports.end(held)
    await ports.released()
    assert bridge.interruptions == {}


async def test_a_component_reconciles_when_it_starts(bridge, private_bus, client):
    from bigscreen_contract.fakes.service import build, serve

    await client.request_name("org.bigscreen.Ambient")
    stray = await BridgePorts(client).guard("ambient", "before")
    other = await private_bus.connect()
    copy = await serve(other, build("ambient", other), name="org.example.Copy")
    assert stray in bridge.interruptions  # not the owner: nothing of its own to end
    await copy.close()
    served = await serve(client, build("ambient", client))
    assert bridge.interruptions == {}
    await served.close()
    other.disconnect()


@pytest.mark.parametrize("second", ["call", "call_as_bridge"])
@pytest.mark.parametrize(
    "first, size, expand, above, preempted",
    [
        # A person opened it. Only another fullscreen overlay comes over it, and only when it is fullscreen.
        ("call", "fullscreen", False, "fullscreen", True),
        ("call", "fullscreen", False, "interactive", False),
        ("call", "fullscreen", False, "passive", False),
        ("call", "interactive", False, "fullscreen", False),
        ("call", "interactive", False, "passive", False),
        ("call", "passive", False, "passive", True),  # it has no keyboard
        # A person expanded what the bridge showed.
        ("call_as_bridge", "passive", True, "fullscreen", True),
        ("call_as_bridge", "passive", True, "passive", False),
        # Nobody's.
        ("call_as_bridge", "fullscreen", False, "passive", True),
        ("call_as_bridge", "interactive", False, "passive", True),
    ],
)
async def test_what_comes_over_an_overlay_that_a_person_has(first, size, expand, above, preempted, second):
    async with fake_target(make(GlanceModel)) as (target, model):
        shown = {"content": {"type": "notification", "title": "low"}, "priority": 10, "key": "low"}
        await getattr(target, first)("show", **shown, presentation=size)
        if expand:
            await target.call("expand")
            await target.call_as_bridge("show", **shown)  # new content, still expanded by a person
        high = {"type": "notification", "title": "high"}
        await getattr(target, second)("show", content=high, priority=90, presentation=above)
        assert model.active.title == ("high" if preempted else "low") and len(model.queue) == 1
        if preempted:
            await target.call("dismiss")
            assert model.active.title == "low" and model.queue == []


@pytest.mark.parametrize("command", ["show", "open"])
async def test_the_camera_that_a_person_asked_for_is_theirs(command):
    """The bridge brings the answer to a request that was made on the television (section 2)."""
    async with fake_target(make(GlanceModel)) as (target, model):
        entity = {"entity": "camera.door"}
        ready = {**entity, "sources": [{"kind": "snapshot", "url": f"{ORIGIN}/s"}]}

        def asked(camera):
            if command == "show":
                return {"content": {"type": "camera", **camera}, "presentation": "fullscreen"}
            return {"experience": "camera", "params": camera}

        assert (await target.call(command, **asked(entity))).result["forwarded"] is True
        await target.call_as_bridge(command, **asked({**ready, "entity": "camera.other"}))
        assert not model.active.person
        await target.call("dismiss")
        for theirs in (True, False):  # one request, one answer
            await target.call_as_bridge(command, **asked(ready))
            assert model.active.person is theirs
            await target.call("dismiss")


async def test_new_content_says_anew_who_opened_it():
    async with fake_target(make(GlanceModel)) as (target, model):
        shown = {"content": {"type": "notification", "title": "x"}, "presentation": "fullscreen", "key": "x"}
        await target.call("show", **shown)
        assert model.active.person
        await target.call_as_bridge("show", **shown)
        assert not model.active.person
        await target.bridge.stop()  # then nobody is the bridge
        await target.call_as_bridge("show", **shown)
        assert model.active.person
