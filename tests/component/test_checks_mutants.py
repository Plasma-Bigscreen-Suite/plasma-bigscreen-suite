import pytest

from bigscreen_contract.checks.takeover import expect_abandoned
from bigscreen_contract.fakes.ambient import AmbientModel
from bigscreen_contract.fakes.assist import AssistModel
from bigscreen_contract.fakes.glance import GlanceModel
from bigscreen_contract.fakes.service import serve
from bigscreen_contract.registry import load, run_check
from tests.fixtures.mutants import (
    FULLSCREEN,
    MANUAL,
    MUTANTS,
    PASSING,
    RELEASED,
    SPEECH,
    AmbientMapsBeforeReply,
    AmbientQueuesStop,
    AssistQueuesCancel,
    GlanceQueuesDismiss,
)

from .kit import fake_target, make, run


@pytest.mark.parametrize("name", list(MUTANTS))
async def test_mutant_fails_exactly_the_expected_check(name):
    model, interface, check_id, text = MUTANTS[name]
    result = await run(make(model), check_id, interface_class=interface)
    assert result.status == "failed", f"{check_id} passed against {name}"
    assert text in result.detail, result.detail


@pytest.mark.parametrize("name", list(PASSING))
async def test_variants_the_contract_allows_pass(name):
    model, check_id, text = PASSING[name]
    result = await run(make(model), check_id)
    if text is None:  # the check cannot run against this variant
        assert result.status == "skipped" and "unavailable" in result.detail
        return
    assert result.status == "passed", result.detail
    assert text in result.detail


@pytest.mark.parametrize("name", list(RELEASED))
async def test_a_component_without_the_feature_passes_as_before(name):
    model, check_ids = RELEASED[name]
    for check_id in check_ids:
        result = await run(make(model), check_id)
        assert result.status == "skipped" and "sound_takeover" in result.detail, result.detail


async def test_a_released_glance_still_passes_the_older_interruption_check():
    result = await run(make(RELEASED["ReleasedGlance"][0]), "g5.interruption")
    assert result.status == "passed", result.detail


async def test_a_turn_without_speech_says_that_the_order_was_not_exercised():
    result = await run(make(AssistModel), SPEECH)
    assert result.status == "passed" and "no sound recorded, order not exercised" in result.detail


async def test_a_turn_that_ends_by_itself_may_give_the_sound_back():
    class Ends(AssistModel):
        async def take_sound(self, reason):
            await super().take_sound(reason)
            self.schedule(0.1, lambda: self._end("done"))

    result = await run(make(Ends), SPEECH)
    assert result.status == "passed", result.detail


@pytest.mark.parametrize("model, check_id", [(GlanceModel, FULLSCREEN), (AmbientModel, MANUAL)])
async def test_a_component_without_the_journal_passes_with_a_note(monkeypatch, model, check_id):
    monkeypatch.setattr("bigscreen_contract.checks.takeover.TESTING_NAME", "org.example.NotServed")
    result = await run(make(model), check_id)
    assert result.status == "passed" and "order not checked" in result.detail


@pytest.mark.parametrize(
    "model, check_id",
    [(GlanceQueuesDismiss, FULLSCREEN), (AssistQueuesCancel, SPEECH), (AmbientQueuesStop, MANUAL)],
)
async def test_a_queued_stop_fails_also_without_the_journal(monkeypatch, model, check_id):
    monkeypatch.setattr("bigscreen_contract.checks.takeover.TESTING_NAME", "org.example.NotServed")
    result = await run(make(model), check_id)
    assert result.status == "failed" and "was not answered within 1 s while Begin" in result.detail


async def test_a_surface_before_the_stop_is_not_called_one_after_it():
    async with fake_target(make(AmbientMapsBeforeReply)) as (target, model):
        await expect_abandoned(target, ("start", {"reason": "remote"}), ("stop", {}), "surface")
        assert [event for event, _ in model.journal] == ["surface"]


@pytest.mark.parametrize("check_id", ["c1.arguments.show", "c1.arguments.open", "g2.open", "g9.lock"])
async def test_glance_checks_without_a_trusted_origin(check_id):
    result = await run(make(GlanceModel), check_id, trusted=None)
    assert result.status == "passed", result.detail
    if check_id == "c1.arguments.show":
        assert "need a trusted URL and were not sent" in result.detail


async def test_checks_needing_a_peer_are_skipped_without_it():
    for check_id, options in (("g9.lock", {"lock": False}), ("g5.interruption", {"bridge": False})):
        result = await run(make(GlanceModel), check_id, **options)
        assert result.status == "skipped" and "could not own" in result.detail
    result = await run(make(AmbientModel), "a9.start-overrides", peers=False)
    assert result.status == "skipped"
    result = await run(make(GlanceModel), "c1.single-instance")
    assert result.status == "skipped" and "--launch" in result.detail


async def test_trusted_origin_check_runs_only_when_configured():
    result = await run(make(GlanceModel), "g2.trusted-url", trusted=None)
    assert result.status == "skipped" and "--trusted-origin" in result.detail


async def test_start_overrides_skips_when_glance_is_already_on_the_bus(private_bus):
    async with fake_target(make(AmbientModel)) as (target, _):
        other = await target.peers()
        served = await serve(other, GlanceModel())
        result = await run_check(load()["a9.start-overrides"], target)
        assert result.status == "skipped" and "org.bigscreen.Glance is already on this bus" in result.detail
        await served.close()
        other.disconnect()
