"""What the cross-repository job must keep: its expected files, and its own setup."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = {path.name: path.read_text() for path in (ROOT / ".github/workflows").glob("*.yml")}


def test_the_cross_job_expects_every_cross_test_file():
    """The report fails when an expected file left no results; a new file must be expected too."""
    block = re.search(r"expected-integration: \|\n((?: +tests\.cross\.\w+\n)+)", WORKFLOWS["cross.yml"])
    files = {f"tests.cross.{path.stem}" for path in (ROOT / "tests/cross").glob("test_*.py")}
    assert block and set(block[1].split()) == files


def test_no_workflow_runs_a_setup_script_of_a_component_release():
    """Those of released tags add the KDE neon archive (docs/updates.md, Compatibility checks)."""
    for name, text in WORKFLOWS.items():
        assert not re.search(r"\.cross/|\bci/setup\.sh", text), name


def test_every_set_builds_the_commits_the_plan_looked_up():
    text = WORKFLOWS["cross.yml"]
    assert "compatibility.py --resolve" in text
    assert "BIGSCREEN_CROSS_COMMITS=${{ matrix.commits }}" in text


def phases():
    """The text of the three jobs that run the sets."""
    jobs = re.split(r"(?m)^  (\w+):\n", WORKFLOWS["cross.yml"].split("\njobs:\n")[1])
    return {name: body for name, body in zip(jobs[1::2], jobs[2::2], strict=True) if name != "plan"}


def test_the_three_phases_run_their_sets_in_the_same_way():
    """One block of inputs, so a set's result does not depend on the phase it runs in."""
    found = phases()
    assert list(found) == ["first", "second", "rest"]
    called = set()
    for name, body in found.items():
        called.add(re.search(r"^    uses: (\S+)", body, re.M)[1])
        assert f"fromJSON(needs.plan.outputs.{name})" in body
        assert "name: Cross (${{ matrix.id }})" in body and "fail-fast: false" in body
        assert re.search(r"^    with: (\S+)$", body, re.M)[1] == ("&set" if name == "first" else "*set")
    assert len(called) == 1


def test_a_failing_phase_does_not_stop_the_sets_after_it():
    for name in ("second", "rest"):
        assert "!cancelled() && needs.plan.result == 'success'" in phases()[name]


def test_the_cache_holds_only_built_programs_and_is_saved_by_the_default_branch():
    text = WORKFLOWS["cross.yml"]
    assert re.findall(r"^ +cache-paths: (.*)$", text, re.M) == ["${{ matrix.cache && 'cross-store' || '' }}"]
    assert re.findall(r"^ +cache-save: (.*)$", text, re.M) == ["default-branch"]
    assert "tests.cross.support.builds key" in text


def test_the_store_knows_the_image_the_sets_run_in():
    text = WORKFLOWS["cross.yml"]
    image = re.search(r"^ +container: (\S+@sha256:[0-9a-f]{64})$", text, re.M)[1]
    assert f"BIGSCREEN_CROSS_IMAGE={image}\n" in text
