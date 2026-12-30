"""CI must not depend on KDE neon's servers: packaging/neon_free.py finds every way back in."""

import re
import runpy
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
guard = runpy.run_path(str(ROOT / "packaging/neon_free.py"))
CROSS = ".github/workflows/cross.yml"


def test_this_repository_is_clean(capsys):
    assert guard["main"]([]) == 0, capsys.readouterr().out


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("tests/tv/Dockerfile", "FROM ubuntu:24.04\nADD https://archive.neon.kde.org/public.key /key\n"),
        ("setup.sh", "\necho deb http://origin.archive.neon.kde.org/user noble main\n"),
        ("scripts/no-extension", "\ncurl https://files.kde.org/neon/images/\n"),
        (CROSS, "container:\n  image: kdeneon/plasma:user\n"),
        (CROSS, "\nrun: sh tests/cross/support/setup-neon.sh install\n"),
        (CROSS, "\nuses: ./.github/workflows/neon-live.yml\n"),
        (CROSS, "\nrun: sh .cross/src/plasma-glance/ci/setup.sh build\n"),
        (".github/workflows/neon-live.yml", "on:\n  pull_request:\n"),
        (".github/workflows/neon-live.yml", "on:\n  workflow_call:\n"),
        (".github/workflows/neon-live.yml", "\non: [schedule, push]\n"),
    ],
)
def test_each_way_to_depend_on_neon_is_caught(name, text):
    found = guard["check"](name, text)
    assert found and all(line.startswith(f"{name}:2: ") for line in found)


def test_only_the_live_workflow_and_documents_may_name_the_archive():
    line = "http://archive.neon.kde.org/user\n"
    assert guard["check"]("docs/install.md", line) == []
    assert guard["check"]("tests/cross/support/setup-neon.sh", line) == []
    assert guard["check"](".github/workflows/neon-live.yml", "on:\n  schedule:\n  workflow_dispatch:\n") == []


def test_the_command_fails_on_a_tracked_file(tmp_path, capsys):
    workflow = tmp_path / CROSS
    workflow.parent.mkdir(parents=True)
    workflow.write_text("run: curl https://archive.neon.kde.org/public.key\n")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    assert guard["main"]([str(tmp_path)]) == 1  # nothing tracked: nothing was checked
    subprocess.run(["git", "-C", str(tmp_path), "add", "."], check=True)
    assert guard["main"]([str(tmp_path)]) == 1
    assert f"{CROSS}:1: depends on a KDE neon server" in capsys.readouterr().out


def test_the_cross_job_expects_every_cross_test_file():
    """The report fails when an expected file left no results; a new file must be expected too."""
    block = re.search(r"expected: \|\n((?: +tests\.cross\.\w+\n)+)", (ROOT / CROSS).read_text())
    files = {f"tests.cross.{path.stem}" for path in (ROOT / "tests/cross").glob("test_*.py")}
    assert block and set(block[1].split()) == files
