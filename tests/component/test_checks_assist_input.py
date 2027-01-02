"""The input checks against an older Assist, an unconfigured one and a misbehaving stream."""

import asyncio
import socket

import pytest
from dbus_next.errors import DBusError
from dbus_next.service import ServiceInterface, method

from bigscreen_contract import assist_input as contract
from bigscreen_contract.checks import assist_input as checks
from bigscreen_contract.client import Reply
from bigscreen_contract.fakes import service
from bigscreen_contract.fakes.assist import AssistModel
from bigscreen_contract.registry import ContractViolation, load, run_check, select

from .kit import fake_target, make, run

IDS = [entry.id for entry in select("assist") if "input" in entry.id]


class OlderAssist(AssistModel):
    def extra_state(self):
        state = super().extra_state()
        del state["remote_input"]
        return state


@pytest.mark.parametrize("check_id", IDS)
async def test_an_assist_without_the_input_is_skipped(check_id):
    result = await run(make(OlderAssist), check_id)
    assert result.status == "skipped" and "no remote_input" in result.detail


async def test_without_home_assistant_no_turn_is_tried():
    result = await run(make(AssistModel, home_assistant=False), "s4.input.turn")
    assert result.status == "skipped" and "no Home Assistant" in result.detail
    assert (await run(make(AssistModel, home_assistant=False), "s4.input.rules")).status == "passed"


async def test_skipped_where_couchloom_cast_already_runs():
    async with fake_target(make(AssistModel)) as (target, _):
        cast = await target.peers()
        await service.own(cast, contract.CALLER)
        result = await run_check(load()["s4.input.turn"], target)
        assert result.status == "skipped" and "already has an owner" in result.detail
        cast.disconnect()


@pytest.fixture
async def stream():
    ours, theirs = socket.socketpair()
    reader, writer = await asyncio.open_connection(sock=ours)
    yield checks.Stream(Reply("x", True, {}, None, None, "", 0.0), reader, writer), theirs
    writer.close()
    theirs.close()


async def test_a_stream_that_breaks_the_contract(stream, monkeypatch):
    monkeypatch.setattr(checks, "EXPIRY_WINDOW", 0.1)
    turn, assist = stream
    assert await turn.closed() is False
    assist.sendall(contract.json_frame({"type": "zz"}))
    with pytest.raises(ContractViolation, match="unknown object"):
        await turn.next()
    assist.sendall(contract.frame(contract.AUDIO, b"ab"))
    with pytest.raises(ContractViolation, match="only JSON"):
        await turn.next()
    assist.sendall(contract.json_frame({"type": "state", "state": "processing"}))
    assist.close()
    with pytest.raises(ContractViolation, match="without result"):
        await turn.last()


async def test_a_stream_with_a_bad_frame(stream):
    turn, assist = stream
    assist.sendall(contract.frame(0x09, b""))
    with pytest.raises(ContractViolation, match="a frame of type 9"):
        await turn.next()


class Refuses(ServiceInterface):
    """An `Open` that fails as a D-Bus call, or never answers."""

    def __init__(self, model, bus):
        super().__init__(contract.INTERFACE)
        self.model = model

    @method()
    async def Open(self, request: "s", stream: "h") -> "s":
        await asyncio.sleep(self.model.open_delay)
        raise DBusError("org.example.Error", "no")

    def close(self):
        pass


@pytest.mark.parametrize(("delay", "text"), [(0, "must answer with one string"), (1, "gave no reply")])
async def test_open_without_a_reply_fails(monkeypatch, delay, text):
    monkeypatch.setattr(service, "InputInterface", Refuses)
    monkeypatch.setattr(checks, "EXECUTE_TIMEOUT", 0.3)
    monkeypatch.setattr(AssistModel, "open_delay", delay, raising=False)
    result = await run(make(AssistModel), "s4.input.caller")
    assert result.status == "failed" and text in result.detail


async def test_a_taken_name_leaves_no_input_behind(private_bus, connection):
    served = await service.serve(connection, AssistModel())
    other = await private_bus.connect()
    before = len(other._user_message_handlers)
    with pytest.raises(service.NameTaken):
        await service.serve(other, AssistModel())
    assert len(other._user_message_handlers) == before
    other.disconnect()
    await served.close()
