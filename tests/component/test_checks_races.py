"""The checks while the fake bridge records a call later than the kit hears from the component.

The bridge and the kit are two connections: D-Bus does not order what each of them receives.
"""

import asyncio

import pytest
from dbus_next import Message
from dbus_next.message_bus import BaseMessageBus as MessageBus

from bigscreen_contract.client import Target
from bigscreen_contract.fakes.assist import AssistModel
from bigscreen_contract.fakes.glance import GlanceModel
from bigscreen_contract.registry import SIGNAL_WINDOW, load, run_check
from tests.fixtures.mutants import (
    AssistAnswersBeforeBegin,
    AssistTakesNothing,
    AssistWorksInOrder,
    BeginsAfterShowing,
    EndsBeforeFocus,
    ShowsStateBeforeReply,
)

from .kit import fake_target, make, run

LATE = 0.3  # seconds; well inside SIGNAL_WINDOW


def record_begin_late(monkeypatch, seconds):
    """`Begin` and `Guard` are delivered to the fake bridge only after `seconds`, and so is all that
    follows them on its connection: D-Bus keeps the order between one sender and one receiver."""
    deliver = MessageBus._process_message
    held = {}  # per connection: what waits, in order

    def release(bus):
        for message in held.pop(bus):
            deliver(bus, message)

    def late(self, message):
        if self not in held and message.member in ("Begin", "Guard"):
            held[self] = []
            asyncio.get_running_loop().call_later(seconds, release, self)
        if self in held:
            held[self].append(message)
        else:
            deliver(self, message)

    monkeypatch.setattr(MessageBus, "_process_message", late)


async def test_the_interruption_check_waits_for_the_begin_call(monkeypatch):
    record_begin_late(monkeypatch, LATE)
    result = await run(make(ShowsStateBeforeReply), "g5.interruption")
    assert result.status == "passed", result.detail


async def test_a_begin_sent_after_the_overlay_is_shown_fails():
    result = await run(make(BeginsAfterShowing), "g5.interruption")
    assert result.status == "failed", "passed although Begin was sent after the overlay was shown"
    assert "exactly one Begin before the fullscreen overlay, got 0" in result.detail, result.detail


def refuses(self, message, send_reply):
    send_reply(Message.new_error(message, "org.freedesktop.DBus.Error.Failed", "no"))


def says_nothing(self, message, send_reply):
    pass


@pytest.mark.parametrize("ping", [refuses, says_nothing])
async def test_without_an_answer_to_ping_the_begin_cannot_be_counted(monkeypatch, ping):
    monkeypatch.setattr(MessageBus, "_default_ping_handler", ping)
    result = await run(make(GlanceModel), "g5.interruption")
    assert result.status == "failed", result.detail
    assert "did not answer org.freedesktop.DBus.Peer.Ping" in result.detail, result.detail


async def test_a_state_that_cannot_be_read_during_end_is_not_called_a_missing_end(monkeypatch):
    read = Target.prop

    async def stuck_during_end(self, name):
        if any(c.member == "End" and not c.replied for c in self.bridge.calls):
            await asyncio.sleep(SIGNAL_WINDOW + 0.5)
        return await read(self, name)

    monkeypatch.setattr(Target, "prop", stuck_during_end)
    result = await run(make(EndsBeforeFocus), "g5.interruption")
    assert result.status == "failed", result.detail
    assert "State could not be read during End" in result.detail, result.detail


@pytest.mark.parametrize("check_id", ["assist.sound_in_state", "assist.begin_timed_out"])
async def test_a_start_answered_before_the_begin_is_recorded_is_waited_for(monkeypatch, check_id):
    record_begin_late(monkeypatch, LATE)
    result = await run(make(AssistAnswersBeforeBegin), check_id)
    assert result.status == "passed", result.detail


async def test_a_start_without_any_begin_still_fails():
    result = await run(make(AssistTakesNothing), "assist.sound_in_state")
    assert result.status == "failed" and "no Begin reached the bridge" in result.detail, result.detail


async def test_the_state_during_end_is_read_before_it_is_judged(monkeypatch):
    read = Target.prop

    async def slow(self, name):  # State is read at once, the value arrives later
        value = await read(self, name)
        await asyncio.sleep(0.2)
        return value

    monkeypatch.setattr(Target, "prop", slow)
    result = await run(make(EndsBeforeFocus), "g5.interruption")
    assert result.status == "failed", "passed although End came before focus was given back"
    assert "End must come after focus is given back" in result.detail, result.detail


async def test_cancelled_turns_do_not_reach_into_the_next_check():
    """They still have the sound to ask for and to give back when the check that cancelled them ends."""
    async with fake_target(make(AssistWorksInOrder)) as (target, _model):
        for check_id in ("s4.activate-cancel", "s4.activate-cancel", "assist.speech_takes_the_sound"):
            result = await run_check(load()[check_id], target)
            assert result.status == "passed", f"{check_id}: {result.detail}"


def write_late(monkeypatch, bus, seconds):
    """All that `bus` sends leaves it `seconds` later, in order."""
    send = bus.send

    def late(message):
        if not message.serial:
            message.serial = bus.next_serial()
        loop = asyncio.get_running_loop()
        loop.call_later(seconds, send, message)
        return loop.create_future()

    monkeypatch.setattr(bus, "send", late)


async def test_the_component_knows_the_lock_before_the_next_request(monkeypatch):
    """The screen saver and the kit are two connections as well."""
    async with fake_target(make(AssistModel)) as (target, _model):
        write_late(monkeypatch, target.screensaver.bus, LATE)
        result = await run_check(load()["s9.lock"], target)
        assert result.status == "passed", result.detail
        await target.reset()
        assert (await target.call("activate")).ok
