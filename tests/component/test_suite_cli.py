"""The `bigscreen-suite` command line, end to end in this process, and `python -m bigscreen_suite`."""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from bigscreen_suite import cli, state
from bigscreen_suite import cli as cli_module
from bigscreen_suite.fetch import FetchError
from tests.component.suite_support import television
from tests.fixtures import releases


def run(tv, *argv, environ=None):
    return cli.run(list(argv), environ if environ is not None else tv.env, make=lambda env: tv.ctx)


def test_every_command(tmp_path, release_server, capsys):
    tv = television(tmp_path, release_server)
    environ = {**tv.env, "BIGSCREEN_SUITE_ONLY": "glance", "BIGSCREEN_SUITE_NO_AUTO_UPDATE": "1"}
    assert run(tv, "install", environ=environ) == 0
    assert tv.installs() == ["plasma-glance 1.0.0 args=--no-auto-update pin=v1.0.0"]
    assert run(tv, "install", "--only", "ambient") == 0
    assert tv.installs()[-1] == "plasma-ambient 1.0.0 args= pin=v1.0.0"
    assert run(tv, "status", "--json") == 0
    assert run(tv, "doctor") == 0
    assert run(tv, "update", "--only", "glance") == 0
    release_server.latest.pop("plasma-bigscreen-suite", None)
    assert run(tv, "maintain") == 1
    assert run(tv, "uninstall", "--only", "glance") == 0
    assert run(tv, "health") == 0
    assert capsys.readouterr().out.strip() == cli_module.__version__


def test_usage_errors_and_a_busy_suite(tmp_path, release_server, capsys):
    tv = television(tmp_path, release_server)
    assert run(tv, "install", "--only", "tv") == 2
    assert "unknown component or application 'tv'" in capsys.readouterr().err
    assert run(tv, "install", "--apps", "glance") == 2
    assert "glance is not an application" in capsys.readouterr().err
    with state.locked(tv.ctx.paths.state):
        assert run(tv, "install", "--only", "glance") == 75
    assert "try again when it has finished" in capsys.readouterr().err

    def offline(environ):
        raise FetchError("BIGSCREEN_SUITE_GITHUB must be an https:// address")

    assert cli.run(["status"], {}, make=offline) == 2
    assert "must be an https:// address" in capsys.readouterr().err


def test_root_is_refused(tmp_path, release_server, monkeypatch, capsys):
    tv = television(tmp_path, release_server)
    monkeypatch.setattr(cli.os, "getuid", lambda: 0)
    assert run(tv, "install") == 2
    assert "not as root" in capsys.readouterr().err
    assert tv.installs() == []


def test_the_installed_command_line(tmp_path):
    # Only the coverage variables come from this environment, so children are measured too.
    measured = {k: v for k, v in os.environ.items() if k.startswith("COVERAGE")}
    env = {**measured, "HOME": str(tmp_path), "PATH": "/usr/bin:/bin"}
    done = subprocess.run(
        [sys.executable, "-m", "bigscreen_suite", "--version"], env=env, capture_output=True, text=True
    )
    assert done.stdout.startswith("bigscreen-suite ")
    done = subprocess.run(
        [sys.executable, "-m", "bigscreen_suite", "status"], env=env, capture_output=True, text=True
    )
    assert done.returncode == 0
    assert "plasma-glance: not installed" in done.stdout
    with pytest.raises(SystemExit):
        cli.run(["--help"], env)


def test_applications_are_chosen_by_option_or_environment(tmp_path, release_server):
    tv = television(tmp_path, release_server)
    environ = {**tv.env, "BIGSCREEN_SUITE_ONLY": "glance", "BIGSCREEN_SUITE_ALL": "1"}
    assert run(tv, "install", environ=environ) == 0
    assert "stremio-tv: installed" in tv.lines and "flimmer: not available" in tv.lines
    tv.lines.clear()
    assert run(tv, "install", "--only", "ambient", "--apps", "couchside") == 0
    assert "couchside: kept" in tv.lines, "--all installed it already"
    assert tv.installs()[-1] == "plasma-ambient 1.0.0 args= pin=v1.0.0"


def test_what_a_stopped_command_downloaded_is_removed_by_the_next(tmp_path, release_server):
    # systemd stops the update service (shutdown, `systemctl stop`) with SIGTERM to all its
    # processes; here while the new release's health check runs, its download beside it.
    release_server.publish(
        "plasma-bigscreen-suite", "v9.9.9", {"bigscreen-suite-9.9.9.pyz": b"import time\ntime.sleep(60)\n"}
    )
    measured = {k: v for k, v in os.environ.items() if k.startswith("COVERAGE")}
    env = {**releases.television(tmp_path, release_server), **measured}
    downloads = Path(env["XDG_DATA_HOME"]) / "bigscreen-suite/download"
    maintain = [sys.executable, "-m", "bigscreen_suite", "maintain"]
    command = subprocess.Popen(maintain, env=env, stdout=subprocess.DEVNULL, start_new_session=True)
    try:
        deadline = time.monotonic() + 30
        while not (downloads.parent / "releases/9.9.9.new").exists() and time.monotonic() < deadline:
            time.sleep(0.05)
    finally:
        os.killpg(command.pid, signal.SIGTERM)
        command.wait(timeout=30)
    assert list(downloads.rglob("*.pyz")), "a stopped command leaves its download"
    release_server.latest.pop("plasma-bigscreen-suite")
    assert subprocess.run(maintain, env=env, stdout=subprocess.DEVNULL, check=False).returncode == 1
    assert not downloads.exists() or list(downloads.iterdir()) == []


def test_what_is_said_comes_before_what_an_installer_prints_then():
    """Into a pipe or a file, Python keeps its lines back while the installers write theirs."""
    code = (
        "import os, subprocess\nfrom bigscreen_suite.context import Context\n"
        "ctx = Context.from_environment(os.environ)\nctx.out('first')\n"
        "subprocess.run(['echo', 'second'])\nctx.out('third')\n"
    )
    env = {**os.environ, "PYTHONPATH": str(Path(cli.__file__).parents[1])}
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
    assert done.stdout.split() == ["first", "second", "third"]
