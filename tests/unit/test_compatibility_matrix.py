"""Independent updater drift: docs/updates.md, 'Compatibility checks'."""

import runpy
from pathlib import Path

import pytest

from tests.cross.support import builds

plan = runpy.run_path(str(Path(__file__).resolve().parents[2] / "packaging/compatibility.py"))["matrix"]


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
