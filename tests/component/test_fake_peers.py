import asyncio
import json

import pytest
from dbus_next import MessageType

from bigscreen_contract.fakes.bridge import UNKNOWN_OWNER, FakeBridge
from bigscreen_contract.fakes.mpris import FakePlayer
from bigscreen_contract.fakes.screensaver import FakeScreenSaver
from bigscreen_contract.fakes.service import BRIDGE, BRIDGE_PATH, BridgePorts, NameTaken

from .support import dbus_call, get_property, watch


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
    reply = await interruptions(client, "Begin", "ss", ["nobody", "x"])
    assert reply.error_name == UNKNOWN_OWNER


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
