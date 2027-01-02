"""tests/platforms/dnf-install.sh with a dnf that does what a test tells it."""

import os
import subprocess
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "platforms/dnf-install.sh"
SLOW = (
    ">>> Curl error (28): Timeout was reached for http://slow.example/fedora/a.rpm "
    "[Operation too slow. Less than 204800 bytes/sec transferred the last 10 seconds]"
)


@pytest.fixture
def run(tmp_path):
    def run(download="true", install="true", **limits):
        program = tmp_path / "bin/dnf"
        program.parent.mkdir()
        program.write_text(
            f'#!/bin/sh\necho "$*" >>{tmp_path}/calls\n'
            f'case "$*" in\n*clean*) ;;\n*--downloadonly*) {download} ;;\n*) {install} ;;\nesac\n'
        )
        program.chmod(0o755)
        env = {
            "PATH": f"{program.parent}:{os.environ['PATH']}",
            "DNF_SETTINGS_DIR": str(tmp_path / "settings"),
            "DNF_DEADLINE_FILE": str(tmp_path / "deadline"),
            "DNF_PAUSE_SECONDS": "0",
            **{f"DNF_{name}_SECONDS": str(seconds) for name, seconds in limits.items()},
        }
        calls = tmp_path / "calls"
        done = subprocess.run(["sh", SCRIPT, "a", "b"], env=env, capture_output=True, text=True, timeout=60)
        return done, calls.read_text().splitlines() if calls.exists() else []

    return run


def test_it_downloads_and_then_installs_with_the_settings(run, tmp_path):
    done, calls = run()
    assert done.returncode == 0, done.stderr
    install = "install -y --setopt=install_weak_deps=False"
    assert calls == [f"{install} --downloadonly a b", f"{install} a b"]
    assert "minrate=200k\n" in (tmp_path / "settings/90-ci-mirrors.conf").read_text()


def test_it_takes_slow_mirrors_when_there_is_no_faster_one(run, tmp_path):
    """Two attempts with the settings fail, the third is without `minrate` and `timeout`."""
    done, calls = run(f"if grep -q minrate {tmp_path}/settings/*; then echo '{SLOW}'; exit 1; fi")
    assert done.returncode == 0, done.stderr
    assert [call.split()[0] for call in calls] == ["install", "clean"] * 2 + ["install", "install"]
    assert (tmp_path / "settings/90-ci-mirrors.conf").read_text() == "[main]\nmax_parallel_downloads=10\n"
    assert "no mirror is fast enough" in done.stdout


def test_it_keeps_what_the_bootstrap_settled_on(run, tmp_path):
    (tmp_path / "settings").mkdir()
    (tmp_path / "settings/90-ci-mirrors.conf").write_text("[main]\n")
    done, _ = run()
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "settings/90-ci-mirrors.conf").read_text() == "[main]\n"


def test_it_fails_in_time_and_names_the_mirrors(run):
    start = time.monotonic()
    done, calls = run(f"echo '{SLOW}'; exec sleep 50", DOWNLOAD=2)
    assert done.returncode == 1
    assert time.monotonic() - start < 20
    assert "stopped after" in done.stderr and "could not be downloaded in" in done.stderr
    assert done.stderr.rstrip().endswith("slow.example")
    assert len(calls) == 1


@pytest.mark.parametrize("left, calls", [(-5, 0), (2, 1)])
def test_the_end_the_bootstrap_has_set_counts(run, tmp_path, left, calls):
    (tmp_path / "deadline").write_text(f"{int(time.time()) + left}\n")
    done, called = run("exec sleep 50")
    assert done.returncode == 1
    assert "could not be downloaded in" in done.stderr
    assert len(called) == calls


def test_a_missing_package_still_fails_after_four_attempts(run):
    done, calls = run("exit 1")
    assert done.returncode == 1
    assert "dnf failed with status 1" in done.stderr
    assert sum("--downloadonly" in call for call in calls) == 4
    assert calls.count("clean metadata") == 3


@pytest.mark.parametrize("install", ["exit 3", "exec sleep 50"])
def test_a_failed_installation_fails(run, install):
    done, calls = run(install=install, INSTALL=1)
    assert done.returncode == 1
    assert "downloaded but could not be installed" in done.stderr
    assert len(calls) == 2
