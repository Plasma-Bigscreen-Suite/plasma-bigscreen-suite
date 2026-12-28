"""The checks while the fake bridge records a call later than the kit hears from the component.

The bridge and the kit are two connections: D-Bus does not order what each of them receives.
"""

import asyncio

import pytest

from bigscreen_contract.client import Target
from bigscreen_contract.fakes.bridge import FakeBridge
from bigscreen_contract.registry import SIGNAL_WINDOW
from tests.fixtures.mutants import (
    AssistAnswersBeforeBegin,
    AssistTakesNothing,
    EndsBeforeFocus,
    ShowsStateBeforeReply,
)

from .kit import make, run

LATE = 0.3  # seconds; well inside SIGNAL_WINDOW


def record_begin_late(monkeypatch, seconds):
    """`Begin` and `Guard` reach the fake bridge's record only after `seconds`."""
    opened = FakeBridge._open

    async def late(self, *args):
        await asyncio.sleep(seconds)
        return await opened(self, *args)

    monkeypatch.setattr(FakeBridge, "_open", late)


async def test_the_interruption_check_waits_for_the_begin_call(monkeypatch):
    record_begin_late(monkeypatch, LATE)
    result = await run(make(ShowsStateBeforeReply), "g5.interruption")
    assert result.status == "passed", result.detail


async def test_a_begin_later_than_the_signal_window_still_fails(monkeypatch):
    record_begin_late(monkeypatch, SIGNAL_WINDOW + 0.5)
    result = await run(make(ShowsStateBeforeReply), "g5.interruption")
    assert result.status == "failed" and "exactly one Begin" in result.detail, result.detail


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
