"""The evaluator and the suite's own declarations (docs/contracts.md, section 16)."""

import json
from pathlib import Path

import pytest

from bigscreen_suite import apps, components, instructions, probe, requirements, versions
from bigscreen_suite.requirements import RequirementsError

DATA = Path(requirements.__file__).parent / "data"
DECLARATIONS = requirements.load((DATA / "requirements.json").read_text())
PINS = versions.load((DATA.parents[2] / "versions.toml").read_text()).repositories
KNOWN = instructions.load((DATA / "capabilities.toml").read_text())


def need(**about) -> dict:
    return {"id": "x", "code": "a.b", "why": "it needs x", "remedy": {"kind": "text", "text": "do"}, **about}


def judge(facts: dict, *requires, features=(), installed=False) -> requirements.Verdict:
    declaration = {"schema": 1, "component": "c", "requires": list(requires), "features": list(features)}
    known = {name: probe.fact(value) for name, value in facts.items()}
    return requirements.evaluate(requirements.check(declaration), known, installed)


@pytest.mark.parametrize(
    ("condition", "value", "met"),
    [
        ({"is": True}, True, True),
        ({"is": True}, False, False),
        ({"in": ["a", "b"]}, "b", True),
        ({"in": ["a", "b"]}, "c", False),
        ({"min": "6.8.0"}, "6.8", True),
        ({"min": "6.8"}, "6.10.1", True),
        ({"min": "6.8.1"}, "6.8", False),
        ({"max_exclusive": "7"}, "6.99", True),
        ({"max_exclusive": "7"}, "7.0", False),
        ({"matches": "^ma"}, "machine", True),
        ({"matches": "^ma"}, "x", False),
    ],
)
def test_operators(condition, value, met):
    assert judge({"f": value}, need(fact="f", **condition)).state == ("ok" if met else "blocked")
    denied = judge({"f": value}, need(**{"not": {"fact": "f", **condition}}))
    assert denied.state == ("blocked" if met else "ok")


def test_combinators_with_unknown_facts():
    yes, no, unknown = ({"fact": name, "is": True} for name in ("yes", "no", "none"))
    facts = {"yes": True, "no": False}
    for condition, state in [
        ({"all": [yes, unknown]}, "unknown"),
        ({"all": [no, unknown]}, "blocked"),
        ({"all": [yes, yes]}, "ok"),
        ({"any": [yes, unknown]}, "ok"),
        ({"any": [no, unknown]}, "unknown"),
        ({"any": [no, no]}, "blocked"),
        ({"not": unknown}, "unknown"),
    ]:
        assert judge(facts, need(unknown="require", **condition)).state == state, condition


def test_an_unknown_fact_is_assumed_and_named_unless_it_is_required():
    assumed = judge({}, need(fact="f", **{"is": True}))
    assert (assumed.state, assumed.assumed, assumed.usable) == ("ok", ("x",), True)
    required = judge({}, need(fact="f", unknown="require", **{"is": True}))
    assert (required.state, required.usable) == ("unknown", False)
    assert required.unmet[0].undecided
    # One that is certainly missing decides.
    both = judge({"g": 1}, need(fact="f", unknown="require", **{"is": True}), need(fact="g", **{"is": 2}))
    assert both.state == "blocked"


def test_a_missing_feature_limits_and_a_root_step_waits():
    feature = {
        "id": "video",
        "title": "video",
        "without": "Text works.",
        "requires": [need(fact="f", min="2")],
    }
    limited = judge({"f": "1"}, features=[feature])
    assert (limited.state, limited.usable) == ("limited", True)
    lost = limited.limited[0]
    assert (lost.feature, lost.without) == ("video", "Text works.")
    assert (lost.unmet[0].found, lost.unmet[0].wanted) == ('f="1"', 'f min "2"')
    step = judge({"f": False}, need(fact="f", remedy={"kind": "root-step", "step": "s"}, **{"is": True}))
    assert (step.state, [s.code for s in step.steps]) == ("ok", ["a.b"])


def test_what_only_the_installation_needs_is_not_asked_later():
    item = need(fact="f", when="install", **{"is": True})
    assert judge({"f": False}, item).state == "blocked"
    assert judge({"f": False}, item, installed=True).state == "ok"


def test_a_requirement_is_not_asked_of_a_release_that_no_longer_has_it():
    item = need(fact="f", fixed_in="0.10.1", **{"is": True})
    declaration = {"schema": 1, "component": "c", "requires": [item]}
    declaration["features"] = [{"id": "v", "title": "v", "without": "w", "requires": [item]}]
    facts = {"f": probe.fact(False)}

    def state(version: str | None) -> tuple[str, int]:
        found = requirements.evaluate(requirements.check(declaration), facts, False, version)
        return found.state, len(found.limited)

    assert [state(version) for version in ("0.9.9", "0.10.0")] == [("blocked", 1)] * 2
    assert [state(version) for version in ("0.10.1", "0.11.0")] == [("ok", 0)] * 2
    # A release nobody can name is not taken for a fixed one.
    assert [state(version) for version in (None, "unknown")] == [("blocked", 1)] * 2


def test_conditions_are_written_out():
    condition = {
        "any": [{"not": {"fact": "a", "is": 1}}, {"all": [{"fact": "b", "is": 1}, {"fact": "a", "is": 2}]}]
    }
    unmet = judge({"a": 1, "b": 2}, need(**condition)).unmet[0]
    assert unmet.wanted == "not (a is 1) or b is 1 and a is 2"
    assert unmet.found == "a=1, b=2"


@pytest.mark.parametrize(
    ("item", "message"),
    [
        ({"fact": "packaging.primary", "is": "apt"}, "may not decide"),
        ({"not": {"fact": "packaging.os_release.id", "is": "x"}}, "may not decide"),
        ({"fact": "a"}, "exactly one of is, in"),
        ({"fact": "a", "is": 1, "min": "1"}, "exactly one of is, in"),
        ({}, "exactly one of fact"),
        ({"fact": "a", "any": []}, "exactly one of fact"),
        ({"any": []}, "any needs conditions"),
        ({"all": ["x"]}, "all needs conditions"),
        ({"fact": "a", "is": 1, "id": ""}, "id is missing"),
        ({"fact": "a", "is": 1, "why": None}, "why is missing"),
        ({"fact": "a", "is": 1, "code": "Bad"}, "code must look like"),
        ({"fact": "a", "is": 1, "unknown": "maybe"}, "unknown must be"),
        ({"fact": "a", "is": 1, "when": "later"}, "when must be"),
        ({"fact": "a", "is": 1, "fixed_in": "0.10"}, "fixed_in must be a release"),
        ({"fact": "a", "is": 1, "fixed_in": None}, "fixed_in must be a release"),
        ({"fact": "a", "is": 1, "remedy": {"kind": "run"}}, "remedy.kind"),
        ({"fact": "a", "is": 1, "remedy": None}, "remedy.kind"),
        ({"fact": "a", "is": 1, "remedy": {"kind": "package", "then": "x"}}, "remedy.then must be lines"),
        ({"fact": "a", "is": 1, "remedy": {"kind": "package", "then": [1]}}, "remedy.then must be lines"),
        ({"fact": "a", "is": 1, "remedy": {"kind": "package", "first": "x"}}, "remedy.first must be lines"),
    ],
)
def test_what_a_declaration_may_not_say(item, message):
    with pytest.raises(RequirementsError, match=message):
        judge({}, need(**item))


def test_declarations_this_release_cannot_read():
    good = {"schema": 1, "component": "c"}
    for bad, message in (
        ({**good, "schema": 2}, "schema must be 1"),
        ({**good, "component": ""}, "component is missing"),
        ({**good, "features": [{"id": "f", "title": "t"}]}, "a feature's without is missing"),
    ):
        with pytest.raises(RequirementsError, match=message):
            requirements.check(bad)
    with pytest.raises(RequirementsError, match="schema must be 1"):
        requirements.load('{"schema": 3}')


def everything():
    for name, declaration in DECLARATIONS.items():
        for item in declaration["requires"]:
            yield name, item
        for feature in declaration["features"]:
            for item in feature["requires"]:
                yield name, item


def test_the_suites_own_declarations():
    ours = {c.repo for c in components.COMPONENTS} | {a.repo for a in apps.APPS} | {"bigscreen-suite"}
    assert set(DECLARATIONS) == ours
    for name, item in everything():
        for capability in item["remedy"].get("capabilities", []):
            assert capability in KNOWN["capabilities"], (name, item["id"])
        assert item["why"][0].islower() and not item["why"].endswith("."), item["why"]


def test_what_the_next_release_of_a_component_ends_says_so():
    """A requirement that is a defect of a component names the release without it (`fixed_in`), so that
    moving the pin ends it. Remote has no such release yet; it must be added when it has."""
    waits = [
        (name, item.get("fixed_in")) for name, item in everything() if item["code"] == "python.no-dbus-next"
    ]
    assert waits == [
        ("bigscreen-bridge", "0.16.1"),
        ("bigscreen-remote", None),
        ("plasma-assist", "0.10.1"),
    ]


def test_an_application_is_offered_for_what_its_pinned_release_has():
    offered = {}
    for name, item in everything():
        if item["code"] == "app.no-bundle":
            assert item["fact"] == "cpu.machine"
            offered[name] = set(item["in"])
    # Couchside's signed repository has one reference, app/io.github.shreyasajj.Couchside/x86_64/master.
    assert offered.pop("couchside") == {"x86_64"}
    for app in apps.APPS:
        if isinstance(app, apps.Bundle):
            machines, pin = offered.pop(app.repo), PINS.get(app.repo)
            if pin is not None:
                files = {app.asset.format(arch=each, version=pin.version) for each in machines}
                assert files == set(pin.pinned()), app.key
    assert offered == {}


def test_every_fact_a_declaration_reads_is_one_the_probe_reports():
    recorded = json.loads((Path(__file__).parents[1] / "fixtures/facts/neon.json").read_text())["facts"]
    paths = {path for path, _ in probe.flat(recorded)}
    for name, item in everything():
        assert set(requirements._names(item)) <= paths, (name, item["id"])


def test_nothing_known_blocks_nothing_but_what_must_be_known():
    states = {name: requirements.evaluate(d, {}).state for name, d in DECLARATIONS.items()}
    assert {name for name, state in states.items() if state != "ok"} == {"plasma-glance", "plasma-ambient"}
    assert states["plasma-glance"] == "unknown"
