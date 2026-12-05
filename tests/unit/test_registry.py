import asyncio

import pytest

from bigscreen_contract import registry
from bigscreen_contract.registry import ContractViolation, Skipped, expect, register, run_check, select


class FakeTarget:
    def __init__(self, available=frozenset(), reset_error=None):
        self.available = frozenset(available)
        self.notes = []
        self.resets = 0
        self.reset_error = reset_error

    def why_missing(self, needs):
        return "because " + ",".join(needs)

    async def reset(self):
        self.resets += 1
        if self.reset_error:
            raise self.reset_error


@pytest.fixture
def scratch(monkeypatch):
    monkeypatch.setattr(registry, "REGISTRY", {})
    return registry.REGISTRY


def test_registration_rules(scratch):
    async def f(target):
        """First line.

        More."""

    entry = register("x.one", "1", f, components=["glance"], needs=["lock"])
    assert entry.summary == "First line." and entry.components == {"glance"} and entry.needs == {"lock"}
    with pytest.raises(ValueError, match="already registered"):
        register("x.one", "1", f)
    with pytest.raises(ValueError, match="unknown needs"):
        register("x.two", "1", f, needs=["coffee"])
    with pytest.raises(ValueError, match="unknown components"):
        register("x.three", "1", f, components=["toaster"])
    assert register("x.four", "1", f, summary="given").summary == "given"


def test_the_decorator_registers(scratch):
    @registry.check("x.deco", "2", components=["ambient"])
    async def deco(target):
        """Docs."""

    assert scratch["x.deco"].function is deco


def test_select_by_component_and_substring():
    ids = [c.id for c in select("glance")]
    assert "c1.introspection" in ids and "g2.queue" in ids and "a3.configure" not in ids
    assert [c.id for c in select("glance", "g2.qu")] == ["g2.queue"]
    assert ids.index("c1.introspection") < ids.index("g2.queue")
    assert "c1.arguments.get_state" in [c.id for c in select("assist")]


def test_every_check_has_a_section_and_a_summary():
    for entry in registry.load().values():
        assert entry.section in {"1", "2", "3", "4", "5", "6", "9"}, entry.id
        assert entry.summary, entry.id


def test_expect():
    expect(True, "fine")
    with pytest.raises(ContractViolation, match="broken"):
        expect(0, "broken")


async def outcome(function, target=None, timeout=5):
    entry = registry.Check("t.x", "1", frozenset({"glance"}), frozenset(), function, "s")
    return await run_check(entry, target or FakeTarget(), timeout=timeout)


async def test_run_check_passes_with_notes():
    async def ok(target):
        target.notes.append("first")
        target.notes.append("second")

    result = await outcome(ok)
    assert result.status == "passed" and result.detail == "first; second" and result.id == "t.x"


async def test_run_check_reports_a_violation_with_its_section():
    async def bad(target):
        expect(False, "the rule")

    result = await outcome(bad)
    assert result.status == "failed" and result.detail == "[contracts.md section 1] the rule"


async def test_run_check_skips_a_missing_need():
    async def never(target):
        raise AssertionError("not run")

    entry = registry.Check("t.x", "1", frozenset({"glance"}), frozenset({"lock", "bridge"}), never, "s")
    target = FakeTarget(available={"lock"})
    result = await run_check(entry, target)
    assert result.status == "skipped" and result.detail == "needs bridge: because bridge"
    assert target.resets == 0


async def test_run_check_skips_on_request():
    async def skip(target):
        raise Skipped("not here")

    assert (await outcome(skip)).detail == "not here"


async def test_run_check_turns_crashes_and_timeouts_into_failures():
    async def crash(target):
        raise KeyError("boom")

    result = await outcome(crash)
    assert result.status == "failed" and "KeyError" in result.detail

    async def slow(target):
        await asyncio.sleep(5)

    result = await outcome(slow, timeout=0.05)
    assert result.status == "failed" and "did not finish within 0.05 s" in result.detail


async def test_a_failed_reset_is_a_failure():
    async def fine(target):
        return None

    result = await outcome(fine, FakeTarget(reset_error=ContractViolation("no owner")))
    assert result.status == "failed" and "no owner" in result.detail
