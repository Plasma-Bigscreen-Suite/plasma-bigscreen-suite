"""Every dnf of the CI leaves a slow mirror and has a time limit: tests/platforms/dnf-install.sh."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = "tests/platforms/dnf-install.sh"
BOOTSTRAPS = {".github/workflows/cross.yml", ".github/workflows/platform-legs.yml"}
SETTINGS = re.compile(r"printf '(\[main\]\\n[^']*)' >([^\s;]+)")


def files():
    found = [*(ROOT / ".github/workflows").glob("*.yml"), *(ROOT / "tests").rglob("*.sh"), ROOT / "get.sh"]
    return {path.relative_to(ROOT).as_posix(): path.read_text() for path in found}


def code(text):
    """The lines without the comments."""
    return [line for line in text.splitlines() if not line.lstrip().startswith("#")]


def test_the_settings_leave_a_slow_mirror_and_then_take_one():
    """Options of dnf5.conf(5); minrate for `timeout` seconds ends a download, 1000 bytes is dnf's own."""
    strict, loose = (text for text, _ in SETTINGS.findall((ROOT / SCRIPT).read_text()))
    assert strict == r"[main]\nminrate=200k\ntimeout=10\nmax_parallel_downloads=10\n"
    assert loose == r"[main]\nmax_parallel_downloads=10\n"


def test_the_bootstraps_write_the_same_settings():
    settings = [text for text, _ in SETTINGS.findall((ROOT / SCRIPT).read_text())]
    for name in BOOTSTRAPS:
        written = SETTINGS.findall(files()[name])
        assert written == [(text, "/etc/dnf/libdnf5.conf.d/90-ci-mirrors.conf") for text in settings], name


@pytest.mark.parametrize(
    "name, job, tests", [("platform-legs.yml", 30 * 60, 0), ("cross.yml", 60 * 60, 10 * 60)]
)
def test_the_limits_end_before_the_job_does(name, job, tests):
    """Otherwise the job is cancelled without the message. 30 minutes is the shared workflow's default."""
    text = files()[f".github/workflows/{name}"]
    limit = re.search(r"^ +timeout-minutes: (\d+)$", text, re.M)
    assert int(limit[1]) * 60 == job if limit else job == 30 * 60
    (downloads,) = re.findall(r"date \+%s\) \+ (\d+)\)\)\" >/run/dnf-deadline", text)
    install = re.search(r"DNF_INSTALL_SECONDS:-(\d+)", (ROOT / SCRIPT).read_text())
    assert int(downloads) + int(install[1]) + tests <= job - 120


def test_every_installation_with_dnf_has_the_settings_and_a_time_limit():
    installing = {
        name: [line for line in code(text) if re.search(r"\bdnf5?\s[^|;&]*\binstall\b", line)]
        for name, text in files().items()
    }
    assert {name for name, lines in installing.items() if lines} == {SCRIPT, *BOOTSTRAPS}
    for name, lines in installing.items():
        assert all(re.search(r"\btimeout -k 10 \S+ dnf ", line) for line in lines), name


def test_the_containers_install_through_the_script():
    for name in ("platforms/setup.sh", "platforms/services.sh", "cross/support/setup-fedora.sh"):
        (line,) = [line for line in code(files()[f"tests/{name}"]) if "dnf-install.sh" in line]
        assert line.lstrip().startswith("sh "), name
