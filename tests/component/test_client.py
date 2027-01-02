import asyncio
import json
import time
from contextlib import asynccontextmanager

import pytest
from dbus_next.errors import DBusError
from dbus_next.service import ServiceInterface, method

from bigscreen_contract import spec
from bigscreen_contract.client import Target, parse_reply
from bigscreen_contract.fakes.ambient import AmbientModel
from bigscreen_contract.fakes.assist import AssistModel
from bigscreen_contract.fakes.glance import GlanceModel
from bigscreen_contract.fakes.screensaver import FakeScreenSaver
from bigscreen_contract.fakes.service import BridgePorts
from bigscreen_contract.registry import SIGNAL_WINDOW, ContractViolation, load, run_check

from .kit import fake_target, make


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("nope", "not JSON"),
        ("[]", "not a JSON object"),
        ('{"ok": true, "result": {}}', "no string id"),
        ('{"id": "a", "ok": 1, "result": {}}', "no boolean ok"),
        ('{"id": "a", "ok": true}', "needs a result object"),
        ('{"id": "a", "ok": true, "result": {}, "error": {}}', "has no error"),
        ('{"id": "a", "ok": false}', "needs an error object"),
        (
            '{"id": "a", "ok": false, "error": {"code": "busy", "message": "m"}, "result": {}}',
            "has no result",
        ),
        ('{"id": "a", "ok": false, "error": {"code": "oops", "message": "m"}}', "closed list"),
        ('{"id": "a", "ok": false, "error": {"code": "busy"}}', "no text message"),
    ],
)
def test_parse_reply_rejects_each_malformed_shape(text, rule):
    with pytest.raises(ContractViolation, match=rule):
        parse_reply(text)


def test_parse_reply_accepts_both_shapes():
    ok = parse_reply('{"id": "a", "ok": true, "result": {"x": 1}}', 0.5)
    assert ok.ok and ok.result == {"x": 1} and ok.seconds == 0.5
    error = parse_reply('{"id": "", "ok": false, "error": {"code": "busy", "message": "m"}}')
    assert error.code == "busy" and error.message == "m" and error.result is None


class Scripted(ServiceInterface):
    """A peer at the Glance path that answers Execute with a fixed text or a D-Bus error."""

    def __init__(self):
        super().__init__(spec.GLANCE.interface)
        self.answer = '{"id": "x", "ok": true, "result": {}}'
        self.delay = 0

    @method()
    async def Execute(self, request: "s") -> "s":
        await asyncio.sleep(self.delay)
        if self.answer is None:
            raise ValueError("crash")
        if self.answer == "echo-busy":
            request_id = json.loads(request)["id"]
            return json.dumps({"id": request_id, "ok": False, "error": {"code": "busy", "message": "m"}})
        return self.answer


@pytest.fixture
async def scripted(private_bus, connection):
    peer = await private_bus.connect()
    interface = Scripted()
    peer.export(spec.GLANCE.path, interface)
    await peer.request_name(spec.GLANCE.bus_name)
    target = await Target(connection, spec.GLANCE).open()
    yield target, interface
    peer.disconnect()


async def test_send_checks_the_reply_shape(scripted):
    target, interface = scripted
    assert (await target.send({"id": "x"})).ok
    interface.answer = '{"id": "x", "ok": false, "error": {"code": "nope", "message": "m"}}'
    with pytest.raises(ContractViolation, match="closed list"):
        await target.send({"id": "x"})
    with pytest.raises(ContractViolation, match="is not the request id"):
        interface.answer = '{"id": "other", "ok": true, "result": {}}'
        await target.call("get_state")


async def test_a_dbus_error_or_no_reply_is_a_violation(scripted, monkeypatch):
    target, interface = scripted
    interface.answer = None
    with pytest.raises(ContractViolation, match="not the D-Bus error"):
        await target.send({"id": "x"})
    interface.answer = '{"id": "x", "ok": true, "result": {}}'
    interface.delay = 1
    monkeypatch.setattr("bigscreen_contract.client.EXECUTE_TIMEOUT", 0.1)
    with pytest.raises(ContractViolation, match="no reply within"):
        await target.send({"id": "x"})


async def test_property_and_introspection_failures(scripted, connection):
    target, _ = scripted
    with pytest.raises(ContractViolation, match="reading the property State failed"):
        await target.prop("State")
    node = await target.introspection()
    assert [i.name for i in node.interfaces if i.name == spec.GLANCE.interface]
    nobody = Target(connection, spec.GLANCE, bus_name="org.bigscreen.Nobody")
    with pytest.raises(ContractViolation, match="Introspect failed"):
        await nobody.introspection()


async def test_get_state_must_not_fail(scripted):
    target, interface = scripted
    interface.answer = "echo-busy"
    with pytest.raises(ContractViolation, match="get_state never fails"):
        await target.state()


async def test_open_needs_an_owner(connection):
    with pytest.raises(ContractViolation, match="has no owner"):
        await Target(connection, spec.GLANCE).open()


async def test_wait_state_names_the_last_state(private_bus):
    async with fake_target(make(GlanceModel)) as (target, _):
        with pytest.raises(
            ContractViolation, match=r"did not become fullscreen within 0.1 s \(last seen: idle\)"
        ):
            await target.wait_state("fullscreen", timeout=0.1)
        assert await target.wait_for(lambda: 5, 1, "x") == 5


async def test_signals_from_another_sender_or_interface_are_ignored(private_bus):
    from dbus_next import Message, MessageType, Variant

    async with fake_target(make(AmbientModel)) as (target, model):
        path, interface = spec.AMBIENT.path, spec.AMBIENT.interface
        target._on_message(
            Message(
                message_type=MessageType.SIGNAL,
                path=path,
                interface=interface,
                member="StateChanged",
                sender=":1.9999",
            )
        )
        target._on_message(
            Message(
                message_type=MessageType.SIGNAL,
                path="/elsewhere",
                interface=interface,
                member="StateChanged",
                sender=target.owner,
            )
        )
        target._on_message(
            Message(
                message_type=MessageType.SIGNAL,
                path=path,
                interface="org.example.Other",
                member="PropertiesChanged",
                sender=target.owner,
            )
        )
        target._on_message(
            Message(
                message_type=MessageType.SIGNAL,
                path=path,
                interface="org.freedesktop.DBus.Properties",
                member="PropertiesChanged",
                sender=target.owner,
                signature="sa{sv}as",
                body=["org.example.Other", {"State": Variant("s", "x")}, []],
            )
        )
        assert target.signals.state_changed == [] and target.signals.properties == []
        model.force_state("active")
        await target.wait_for(lambda: target.signals.state_updates(interface), 2, "no update")
        assert target.signals.state_changed


@pytest.mark.parametrize("factory", [GlanceModel, AmbientModel, AssistModel])
async def test_reset_per_component(factory):
    async with fake_target(make(factory)) as (target, model):
        start = {"glance": ("open", {"experience": "tv-controls"}), "ambient": ("start", {})}
        start["assist"] = ("activate", {})
        command, arguments = start[model.spec.key]
        assert (await target.call(command, **arguments)).ok
        await target.lock(True)
        await target.bridge.stop()
        await target.reset()
        assert model.state == "idle" and not model.locked and target.bridge.running
        assert target.signals.state_changed == [] and target.bridge.calls == []


@pytest.mark.parametrize("check_id", ["s9.lock", "s9.input-lock", "a9.lock", "g9.lock"])
async def test_a_request_after_the_lock_arrives_after_it(check_id):
    factory = {"s": AssistModel, "a": AmbientModel, "g": GlanceModel}[check_id[0]]
    async with fake_target(make(factory), lock=False) as (target, _):
        # as in a real run: the lock has a connection of its own
        bus = await target.peers()
        target.screensaver = await FakeScreenSaver(bus).start()
        target.reasons.pop("lock", None)
        send, last = bus.send, asyncio.get_running_loop().time()

        def slowly(message):  # the lock's connection is behind the one the requests use
            nonlocal last
            last = max(last + 0.001, asyncio.get_running_loop().time() + 0.1)  # and in order
            asyncio.get_running_loop().call_at(last, send, message)

        bus.send = slowly
        result = await run_check(load()[check_id], target)
        assert result.status == "passed", result.detail
        bus.send = send
        bus.disconnect()


@asynccontextmanager
async def asking_the_bridge(target, turns):
    """The component asks for the sound and gives it back `turns` times by itself, one after the other."""
    service = await target.peers()
    ports = BridgePorts(service)

    async def work():
        for _ in range(turns):
            interruption = await ports.begin("assist", "assist_speech")
            await asyncio.sleep(0.2)
            await ports.end(interruption)

    task = asyncio.create_task(work())
    try:
        await target.wait_for(lambda: target.bridge.calls, 2, "nothing was asked")
        yield task
    finally:
        await task
        service.disconnect()


async def test_reset_waits_until_the_bridge_is_no_longer_asked():
    async with fake_target(make(AssistModel)) as (target, _model), asking_the_bridge(target, 3) as work:
        await target.reset()
        await asyncio.sleep(0.5)
        assert work.done() and target.bridge.calls == [] and target.bridge.interruptions == {}


async def test_reset_waits_for_a_call_that_ends_in_an_error():
    """`replied` stays None then, so it cannot tell a call that runs from one that is over."""
    async with fake_target(make(AssistModel)) as (target, _model):
        answer = asyncio.Event()

        async def hold(_call):
            await answer.wait()
            raise DBusError("org.freedesktop.DBus.Error.Failed", "no")

        target.bridge.on_begin = hold
        beginning = asyncio.create_task(BridgePorts(target.bus).begin("assist", "assist_speech"))
        await target.wait_for(lambda: target.bridge.calls, 2, "no Begin")
        resetting = asyncio.create_task(target.reset())
        await asyncio.sleep(0.3)
        assert not resetting.done()
        answer.set()
        await asyncio.wait_for(resetting, 1)
        assert await beginning is None and target.bridge.calls == []


async def test_reset_goes_on_after_a_while_when_the_sound_is_not_given_back():
    """Whether it must be is for the checks to say; the same interruption is not waited for again."""
    async with fake_target(make(AssistModel)) as (target, _model):
        assert await BridgePorts(target.bus).begin("assist", "assist_speech")
        started = time.monotonic()
        await target.reset()
        assert time.monotonic() - started >= SIGNAL_WINDOW
        assert target.notes == ["the bridge before this check: fake-1 was not ended within 2 s"]
        started = time.monotonic()
        await target.reset()
        assert time.monotonic() - started < SIGNAL_WINDOW / 2 and len(target.notes) == 1


async def test_reset_reports_a_refusal_and_a_lost_owner():
    async with fake_target(make(AmbientModel), lock=False, bridge=False) as (target, model):
        model.fail_next("stop", "busy")
        with pytest.raises(ContractViolation, match="to reset between checks"):
            await target.reset()
        target.bus_name = "org.bigscreen.Gone"
        with pytest.raises(ContractViolation, match="did it crash"):
            await target.reset()


def test_available_and_reasons():
    target = Target(None, spec.ASSIST, trusted_origin="http://h:1/", reasons={"lock": "custom"})
    assert target.available == {"trusted_origin"} and target.trusted_origin == "http://h:1"
    assert (
        target.why_missing(["lock", "launch"])
        == "custom; pass --launch so the kit starts the component itself"
    )
    assert json.dumps(sorted(target.available))
