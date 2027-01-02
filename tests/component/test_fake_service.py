import asyncio
import json
import time

import pytest
from dbus_next import MessageType

from bigscreen_contract import spec
from bigscreen_contract.fakes import service
from bigscreen_contract.fakes.ambient import AmbientModel
from bigscreen_contract.fakes.glance import GlanceModel
from bigscreen_contract.fakes.screensaver import FakeScreenSaver
from bigscreen_contract.fakes.service import (
    TESTING_NAME,
    TESTING_PATH,
    BridgePorts,
    NameTaken,
    build,
    connect,
    serve,
)

from .support import dbus_call, execute, get_property, watch


@pytest.fixture
async def client(private_bus):
    bus = await private_bus.connect()
    yield bus
    bus.disconnect()


@pytest.fixture
async def served_glance(connection):
    served = await serve(connection, build("glance", connection, trusted_origins=("http://127.0.0.1:9",)))
    yield served
    await served.close()


async def until(predicate, timeout=3.0):
    deadline = asyncio.get_running_loop().time() + timeout
    while not predicate():
        assert asyncio.get_running_loop().time() < deadline, "timed out"
        await asyncio.sleep(0.02)


async def test_execute_round_trips_and_signals(served_glance, client):
    signals = await watch(client, spec.GLANCE.path)
    reply = await execute(
        client, spec.GLANCE, {"id": "1", "command": "show", "content": {"type": "notification", "title": "x"}}
    )
    assert reply["ok"] is True
    await until(lambda: len(signals) >= 2)
    assert ("StateChanged", []) in signals
    changed = [body for member, body in signals if member == "PropertiesChanged"]
    assert changed[0][0] == spec.GLANCE.interface and changed[0][1]["State"].value == "passive"
    assert (
        await get_property(client, spec.GLANCE.bus_name, spec.GLANCE.path, spec.GLANCE.interface, "State")
        == "passive"
    )
    assert (
        await get_property(client, spec.GLANCE.bus_name, spec.GLANCE.path, spec.GLANCE.interface, "Protocol")
        == 1
    )
    assert (
        await get_property(client, spec.GLANCE.bus_name, spec.GLANCE.path, spec.GLANCE.interface, "Version")
        == "0.0.0+fake"
    )


async def test_a_change_without_a_new_state_emits_only_state_changed(served_glance, client):
    await execute(
        client, spec.GLANCE, {"id": "1", "command": "show", "content": {"type": "notification", "title": "a"}}
    )
    await asyncio.sleep(0.1)
    signals = await watch(client, spec.GLANCE.path)
    await execute(
        client, spec.GLANCE, {"id": "2", "command": "show", "content": {"type": "notification", "title": "b"}}
    )
    await until(lambda: signals)
    await asyncio.sleep(0.1)
    assert [m for m, _ in signals] == ["StateChanged"]


async def test_the_name_is_refused_when_taken(served_glance, private_bus):
    other = await private_bus.connect()
    with pytest.raises(NameTaken):
        await serve(other, GlanceModel())
    # the refused fake left nothing exported behind
    with pytest.raises(KeyError):
        other._path_exports[spec.GLANCE.path][0]
    other.disconnect()


async def test_timers_fire_without_a_call(served_glance, client):
    await execute(
        client,
        spec.GLANCE,
        {"id": "1", "command": "show", "duration": 1, "content": {"type": "notification", "title": "x"}},
    )
    await until(lambda: served_glance.model.state == "idle", timeout=3)


async def test_testing_interface(served_glance, client):
    async def testing(member, signature="", body=()):
        return await dbus_call(
            client, spec.GLANCE.bus_name, TESTING_PATH, TESTING_NAME, member, signature, body
        )

    model = served_glance.model
    await testing("SetState", "s", ["fullscreen"])
    assert model.state == "fullscreen"
    reply = await testing("SetState", "s", ["nope"])
    assert reply.message_type == MessageType.ERROR and reply.error_name == f"{TESTING_NAME}.Error.InvalidArgs"
    await testing("SetLocked", "b", [True])
    assert model.locked
    await testing("SetLocked", "b", [False])
    await testing("FailNext", "ss", ["show", "busy"])
    reply = await execute(
        client, spec.GLANCE, {"id": "1", "command": "show", "content": {"type": "notification", "title": "x"}}
    )
    assert reply["error"]["code"] == "busy"
    assert (await testing("FailNext", "ss", ["show", "nope"])).message_type == MessageType.ERROR
    model.log("surface")
    ((event, at),) = json.loads((await testing("Journal")).body[0])
    assert event == "surface" and at <= time.monotonic()
    await testing("Reset")
    assert model.state == "idle" and model.journal == []


async def test_the_fake_follows_the_screensaver(private_bus, connection, client):
    model = AmbientModel()
    served = await serve(connection, model)
    saver = await FakeScreenSaver(client).start()  # appears after the fake: read through NameOwnerChanged
    saver.set_active(True)
    await until(lambda: model.locked)
    saver.set_active(False)
    await until(lambda: not model.locked)
    await served.close()
    model2 = AmbientModel()
    saver.set_active(True)
    third = await private_bus.connect()
    served2 = await serve(third, model2)  # the screensaver is already there: GetActive at start
    assert model2.locked
    await served2.close()
    third.disconnect()


async def test_a_lock_while_the_fake_asks_for_it_counts(connection, client, monkeypatch):
    saver = await FakeScreenSaver(client).start()
    ask = service.call

    async def overtaken(bus, message):
        reply = await ask(bus, message)
        assert reply.body == [False]
        saver.set_active(True)
        await until(lambda: model.locked)
        return reply

    model = AmbientModel()
    monkeypatch.setattr(service, "call", overtaken)
    served = await serve(connection, model)
    assert model.locked
    await served.close()


async def test_bridge_ports_without_a_bridge(connection):
    ports = BridgePorts(connection)
    assert await ports.begin("glance", "x") is None
    assert await ports.take("glance", "x") is None
    assert await ports.guard("glance", "x") is None
    assert await ports.end("x") is None
    assert await ports.glance({"request_id": "r"}) is None


async def test_close_after_the_connection_is_gone(private_bus):
    bus = await private_bus.connect()
    served = await serve(bus, build("assist", bus))
    bus.disconnect()
    await asyncio.sleep(0.05)
    await served.close()


async def test_build_and_connect(private_bus, monkeypatch):
    bus = await connect(private_bus.address)
    assert isinstance(build("ambient", bus), AmbientModel)
    with pytest.raises(ValueError):
        build("nope", bus)
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", private_bus.address)
    session = await connect(None)
    assert session.unique_name
    session.disconnect()
    bus.disconnect()
    assert json.loads(await build("assist", bus).execute('{"id":"a","command":"get_state"}'))["ok"]


async def test_a_peer_that_never_answers_counts_as_absent(connection, client):
    from dbus_next import Message
    from dbus_next.service import ServiceInterface, method

    from bigscreen_contract.fakes.service import call

    class Slow(ServiceInterface):
        def __init__(self):
            super().__init__("org.example.Slow")

        @method()
        async def Wait(self):
            await asyncio.sleep(5)

    client.export("/slow", Slow())
    await client.request_name("org.example.Slow")
    message = Message(
        destination="org.example.Slow", path="/slow", interface="org.example.Slow", member="Wait"
    )
    assert await call(connection, message, timeout=0.1) is None
