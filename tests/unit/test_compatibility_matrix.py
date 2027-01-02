"""Independent updater drift: docs/updates.md, 'Compatibility checks'."""

import json
import runpy
from pathlib import Path

import pytest

from tests.cross.support import builds

module = runpy.run_path(str(Path(__file__).resolve().parents[2] / "packaging/compatibility.py"))
plan = module["matrix"]


def baseline():
    return builds.refs({"BIGSCREEN_CROSS_REFS": ""})


def chosen(case):
    return dict(word.split("=", 1) for word in case["refs"].split())


def test_no_core_change_runs_exact_tested_set_once():
    for overrides in ("", "ha-bigscreen-bridge=v99.0.0 stremio-tv=v99.0.0"):
        cases = plan({"BIGSCREEN_CROSS_REFS": overrides})["include"]
        assert len(cases) == 1
        assert cases[0]["id"] == "tested"
        assert chosen(cases[0]) == baseline()


def test_one_upgrade_checks_both_directions_without_duplicate_runs():
    old = baseline()
    name = "bigscreen-bridge"
    cases = plan({"BIGSCREEN_CROSS_REFS": f"{name}=v99.0.0"})["include"]
    assert [case["id"] for case in cases] == ["tested", "proposed"]
    assert chosen(cases[1]) == {**old, name: "v99.0.0"}


def test_every_independently_advanced_and_lagging_peer_is_exercised():
    old = baseline()
    new = dict.fromkeys(old, "v99.0.0")
    cases = plan({"BIGSCREEN_CROSS_REFS": " ".join(f"{name}={ref}" for name, ref in new.items())})["include"]
    sets = [chosen(case) for case in cases]
    assert len(cases) == 12
    assert len({case["id"] for case in cases}) == len(cases)
    assert len({case["refs"] for case in cases}) == len(cases)
    assert old in sets and new in sets
    for name in old:
        assert {**old, name: new[name]} in sets
        assert {**new, name: old[name]} in sets


@pytest.mark.parametrize("override", ["unknown=main", "plasma-glance=$(whoami)", "plasma-assist=-bad"])
def test_untrusted_ref_input_fails_before_generating_jobs(override):
    with pytest.raises(ValueError, match="BIGSCREEN_CROSS_REFS"):
        plan({"BIGSCREEN_CROSS_REFS": override})


ALL_NEW = {"BIGSCREEN_CROSS_REFS": " ".join(f"{name}=v99.0.0" for name in builds.refs({}))}


class Resolver:
    """Gives every (repository, ref) its own commit, and remembers what it was asked."""

    def __init__(self):
        self.asked = []

    def __call__(self, name, ref):
        self.asked.append((name, ref))
        return f"{len(self.asked):040x}"


def test_each_distinct_ref_is_resolved_once_and_the_sets_stay_the_same():
    resolver = Resolver()
    resolved = module["resolved"](ALL_NEW, resolver)
    assert len(resolver.asked) == len(set(resolver.asked)) == 10
    cases = resolved["matrix"]["include"]
    assert [{"id": case["id"], "refs": case["refs"]} for case in cases] == plan(ALL_NEW)["include"]
    where = dict(zip(resolver.asked, (f"{n:040x}" for n in range(1, 11)), strict=True))
    for case in cases:
        pairs = builds.commits(case["commits"], "commits")
        assert dict(pairs) == {name: where[name, ref] for name, ref in chosen(case).items()}


def test_tested_and_proposed_hold_every_revision_and_come_first():
    """So the sets after them have nothing left to build."""
    resolved = module["resolved"](ALL_NEW, Resolver())
    assert [case["id"] for case in resolved["first"]["include"]] == ["tested"]
    assert [case["id"] for case in resolved["second"]["include"]] == ["proposed"]
    assert len(resolved["rest"]["include"]) == 10
    phases = [case for phase in ("first", "second", "rest") for case in resolved[phase]["include"]]
    assert phases == resolved["matrix"]["include"]
    early = " ".join(case["commits"] for case in phases[:2]).split()
    assert set(early) == set(resolved["plan-commits"].split()) and len(set(early)) == 10


def test_the_set_key_is_that_of_the_commits_alone():
    one, two = (module["resolved"](ALL_NEW, Resolver())["matrix"]["include"] for _ in range(2))
    keys = [case["set-key"] for case in one]
    assert keys == [case["set-key"] for case in two] and len(set(keys)) == 12


def test_the_tested_set_alone_has_empty_later_phases():
    resolved = module["resolved"]({}, Resolver())
    assert len(resolved["first"]["include"]) == 1
    assert resolved["second"] == resolved["rest"] == {"include": []}


LISTED = {
    "refs/tags/v1.0.0": "a" * 40,
    "refs/tags/v1.0.0^{}": "b" * 40,
    "refs/heads/v1.0.0": "c" * 40,
    "refs/heads/feat/x": "d" * 40,
    "refs/heads/other/feat/x": "e" * 40,
}


def test_a_ref_becomes_the_commit_git_would_check_out():
    def git(argv):
        return "".join(f"{commit}\t{name}\n" for name, commit in LISTED.items())

    commit_of = module["commit_of"]
    assert commit_of("plasma-glance", "v1.0.0", git) == "b" * 40  # the commit, not the tag object
    assert commit_of("plasma-glance", "feat/x", git) == "d" * 40
    with pytest.raises(SystemExit, match=r"plasma-glance.*v9\.9\.9"):
        commit_of("plasma-glance", "v9.9.9", git)


def test_a_full_commit_needs_no_lookup():
    assert module["commit_of"]("plasma-glance", "f" * 40, None) == "f" * 40


def test_the_lookup_is_tried_again_and_then_fails_the_plan(monkeypatch):
    tries = []

    def git(argv):
        tries.append(argv)
        if len(tries) < 3:
            raise builds.BuildFailed("no answer")
        return "".join(f"{commit}\t{name}\n" for name, commit in LISTED.items())

    monkeypatch.setattr(module["time"], "sleep", lambda seconds: None)
    assert module["commit_of"]("plasma-glance", "feat/x", git) == "d" * 40 and len(tries) == 3

    def down(argv):
        raise builds.BuildFailed("no answer")

    with pytest.raises(builds.BuildFailed):
        module["commit_of"]("plasma-glance", "feat/x", down)


def test_the_output_is_one_line_per_job_output():
    resolved = module["resolved"](ALL_NEW, Resolver())
    lines = dict(line.split("=", 1) for line in module["outputs"](resolved).splitlines())
    assert set(lines) == {"matrix", "first", "second", "rest", "plan-commits"}
    assert json.loads(lines["matrix"]) == resolved["matrix"]


def test_only_tested_and_proposed_are_shared_and_only_releases_are_cached():
    cases = module["resolved"](ALL_NEW, Resolver())["matrix"]["include"]
    assert [case["id"] for case in cases if case["share"]] == ["tested", "proposed"]
    assert [case["id"] for case in cases if case["cache"]] == ["tested", "proposed"]
    branch = module["resolved"]({"BIGSCREEN_CROSS_REFS": "plasma-glance=feat/x"}, Resolver())
    assert [(c["id"], c["share"], c["cache"]) for c in branch["matrix"]["include"]] == [
        ("tested", True, True),
        ("proposed", True, False),
    ]
