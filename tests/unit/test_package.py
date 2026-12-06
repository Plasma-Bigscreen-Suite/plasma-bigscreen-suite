from pathlib import Path

import bigscreen_suite

ROOT = Path(__file__).resolve().parents[2]


def test_version_falls_back_in_a_checkout(tmp_path):
    assert bigscreen_suite.read_version(tmp_path) == "0.0.0.dev0"


def test_version_reads_the_stamped_file(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "VERSION").write_text("1.2.3\n", encoding="utf-8")
    assert bigscreen_suite.read_version(tmp_path) == "1.2.3"


def test_the_package_reports_a_version():
    assert bigscreen_suite.__version__ == bigscreen_suite.read_version()


def test_agents_rules_are_present():
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    for rule in (
        "Use conventional commit messages",
        "Never mention Claude, Claude Code or Anthropic",
        "Third-party actions are pinned to a full commit SHA",
        "Reporting stays read-only",
    ):
        assert rule in agents
