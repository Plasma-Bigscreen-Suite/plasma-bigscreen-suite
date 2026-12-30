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
