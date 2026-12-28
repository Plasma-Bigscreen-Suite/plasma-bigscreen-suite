"""The stand-ins and the monitor of the cross-repository tests (tests/cross/support), by themselves."""

import asyncio
import json
import time

import pytest
from dbus_next import Message, MessageType

from bigscreen_contract.bus import PrivateBus
from bigscreen_contract.fakes.bridge import FakeBridge
from bigscreen_contract.fakes.service import own
from bigscreen_contract.launch import name_owner
from tests.cross.support.calls import INTERFACE, BridgeCalls
from tests.cross.support.kwin import FakeKWin
from tests.cross.support.stremio import BUS_NAME, OBJECT_PATH, TITLE, FakeStremio

TAKE = '{"release_audio":true,"resume":true}'


@pytest.fixture
async def connect():
    """New connections to one private bus."""
    async with PrivateBus() as private:
        connections = []

        async def new():
            connections.append(await private.connect())
            return connections[-1]

        yield new
        for connection in connections:
            connection.disconnect()


async def execute(client, command, **arguments):
    request = json.dumps({"id": "1", "command": command, **arguments})
    reply = await client.call(
        Message(
            destination=BUS_NAME,
            path=OBJECT_PATH,
            interface=BUS_NAME,
            member="Execute",
            signature="s",
            body=[request],
        )
    )
    assert reply.message_type == MessageType.METHOD_RETURN, reply.body
    return json.loads(reply.body[0])


async def test_the_film_keeps_the_output_when_paused_and_closes_it_when_asked(connect):
    film, client = await FakeStremio(await connect()).start(), await connect()
    assert (await execute(client, "pause"))["result"]["audio_open"] is True
    assert (await execute(client, "pause", release_audio=True))["result"]["audio_open"] is False
    media = (await execute(client, "get_state"))["result"]["media"]
    assert (media["state"], media["audio_open"], film.played) == ("paused", False, [])
    closed = time.time()
    assert (await execute(client, "play"))["ok"]
    assert film.status == "Playing" and film.audio_open and len(film.played) == 1
    assert film.commands == [("pause", {}), ("pause", {"release_audio": True}), ("play", {})]
    assert film.held_audio_at(film.audio[0][0]) and not film.held_audio_at(closed)


async def test_a_film_that_does_not_let_go_says_so_after_its_own_deadline(connect, monkeypatch):
    monkeypatch.setattr("tests.cross.support.stremio.RELEASE_TIME", 0.2)
    film, client = await FakeStremio(await connect()).start(), await connect()
    film.closes_after = None
    pause = asyncio.create_task(execute(client, "pause", release_audio=True))
    await asyncio.sleep(0.1)
    assert (await execute(client, "play"))["error"]["code"] == "busy"
    assert (await pause)["result"]["audio_open"] is True
    assert film.status == "Paused" and film.audio_open


async def test_the_film_is_one_player_through_the_hook_and_through_mpris(connect):
    film, client = await FakeStremio(await connect()).start(), await connect()
    for member in ("Pause", "Play"):
        reply = await client.call(
            Message(
                destination=film.bus_name,
                path="/org/mpris/MediaPlayer2",
                interface="org.mpris.MediaPlayer2.Player",
                member=member,
            )
        )
        assert reply.message_type == MessageType.METHOD_RETURN
        state = (await execute(client, "get_state"))["result"]["media"]["state"]
        assert state == {"Pause": "paused", "Play": "playing"}[member]
    assert film.calls == ["Pause", "Play"] and film.commands == [] and len(film.played) == 1


async def test_the_films_mpris_player_can_be_read_and_says_who_asked(connect):
    """The bridge and Assist read a player with one `GetAll`: a single value that is not valid would
    hide the whole player from them."""
    film, client = await FakeStremio(await connect()).start(), await connect()
    reply = await client.call(
        Message(
            destination=film.bus_name,
            path="/org/mpris/MediaPlayer2",
            interface="org.freedesktop.DBus.Properties",
            member="GetAll",
            signature="s",
            body=["org.mpris.MediaPlayer2.Player"],
        )
    )
    assert reply.message_type == MessageType.METHOD_RETURN, reply.body
    metadata = reply.body[0]["Metadata"].value
    media = (await execute(client, "get_state"))["result"]["media"]
    assert metadata["xesam:title"].value == media["title"] == TITLE
    assert metadata["mpris:length"].value == media["duration"] * 1_000_000
    await execute(client, "pause", release_audio=True)
    await client.call(
        Message(
            destination=film.bus_name,
            path="/org/mpris/MediaPlayer2",
            interface="org.mpris.MediaPlayer2.Player",
            member="Play",
        )
    )
    assert [(sender, what) for _, sender, what in film.asked] == [
        (client.unique_name, "hook pause"),
        (client.unique_name, "mpris Play"),
    ]


async def test_the_film_may_be_there_without_its_control_hook(connect):
    film, client = await FakeStremio(await connect()).start(control=False), await connect()
    assert await name_owner(client, film.bus_name) and not await name_owner(client, BUS_NAME)
    await film.start_control()
    assert (await execute(client, "get_state"))["ok"]


@pytest.mark.parametrize("control", [True, False], ids=["hook", "mpris"])
async def test_the_film_tells_when_it_is_read_and_before_it_answers(connect, control):
    """Read the way the bridge reads it: through the hook where there is one, else through MPRIS."""
    film, client = await FakeStremio(await connect()).start(control=control), await connect()
    reads = []
    film.on_read = lambda: reads.append(film.status)
    properties = Message(
        destination=film.bus_name,
        path="/org/mpris/MediaPlayer2",
        interface="org.freedesktop.DBus.Properties",
        member="GetAll",
        signature="s",
        body=["org.mpris.MediaPlayer2.Player"],
    )
    await client.call(properties)
    assert reads == ([] if control else ["Playing"])
    if control:
        await execute(client, "get_state")
        await execute(client, "pause")
        assert reads == ["Playing"]


async def test_kwin_runs_each_script_once_and_answers_the_one_that_asks_for_the_windows(connect):
    """The bridge's window monitor reports by itself; its other script brings the windows it waits for."""
    kwin, bridge = await FakeKWin(await connect()).start(), await connect()
    kwin.windows = [{"id": "a"}]
    told = []

    def receive(message):
        if message.interface == "org.bigscreen.Bridge":
            told.append((message.member, [json.loads(message.body[0]), *message.body[1:]]))
            return Message.new_method_return(message)

    bridge.add_message_handler(receive)
    await own(bridge, "org.bigscreen.Bridge")

    async def ask(member, *body):
        reply = await bridge.call(
            Message(
                destination="org.kde.KWin",
                path="/Scripting",
                interface="org.kde.kwin.Scripting",
                member=member,
                signature="s" * len(body),
                body=list(body),
            )
        )
        assert reply.message_type == MessageType.METHOD_RETURN, reply.body

    async def run(name):
        told.clear()
        await ask("loadScript", "/a/script.js", name)
        await ask("start")
        await asyncio.sleep(0.1)
        return list(told)

    windows = [{"id": "a"}]
    assert await run("bigscreen-bridge-monitor") == [("ReportWindows", [windows])]
    assert await run("bigscreen-bridge-refresh-7") == [("RefreshWindows", [windows, "7"])]
    await ask("unloadScript", "bigscreen-bridge-monitor")
    assert await run("bigscreen-bridge-monitor") == [("ReportWindows", [windows])]


async def test_the_monitor_has_each_call_with_its_answer(connect):
    monitor = await BridgeCalls(await connect()).start()
    client = await connect()

    async def ask(member, *body):
        return await client.call(
            Message(
                destination="org.bigscreen.Bridge",
                path="/org/bigscreen/Bridge",
                interface=INTERFACE,
                member=member,
                signature="s" * len(body),
                body=list(body),
            )
        )

    bridge = await FakeBridge(await connect()).start()
    await own(client, "org.bigscreen.Assist")
    bridge.begin_options = None
    assert (await ask("Begin", "assist", "r", TAKE)).message_type == MessageType.ERROR
    plain = (await ask("Begin", "assist", "r")).body[0]
    bridge.begin_options = {"release_audio", "resume"}
    taken = json.loads((await ask("Begin", "assist", "r", TAKE)).body[0])["interruption_id"]
    await ask("List")
    for held in (plain, taken):
        await ask("End", held)
    await ask("End", "another", '{"resume":false}')
    for _ in range(250):  # the monitor has its own connection: it may read an answer after the client did
        if monitor.calls[-1].replied:
            break
        await asyncio.sleep(0.02)
    refused, first, second = monitor.begun("assist")
    assert (refused.error, refused.id) == ("org.freedesktop.DBus.Error.UnknownMethod", None)
    assert (first.options, first.id) == (None, plain)
    assert (second.options, second.id) == (json.loads(TAKE), taken)
    assert [call.id for call in monitor.ended("assist")] == [plain, taken]
    assert monitor.named("End")[-1].options == {"resume": False}
    assert monitor.begun("glance") == [] and monitor.named("List")[0].id is None
    assert all(call.sender == client.unique_name and call.replied >= call.time for call in monitor.calls)
