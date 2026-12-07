import asyncio
import io
import runpy
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from bigscreen_contract import cli
from bigscreen_contract.registry import select

PROCS = Path(__file__).resolve().parents[1] / "fixtures" / "procs"
FAKE = f"{sys.executable} -m bigscreen_contract fake"


def test_list(capsys):
    assert cli.main(["list", "assist"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == len(select("assist"))
    assert lines[0].startswith("c1.introspection\t1\t")
    assert cli.main(["list", "--markdown"]) == 0
    table = capsys.readouterr().out
    assert table.startswith("| Check | Section |") and "| `g9.lock` | 9 | glance | lock |" in table


def test_fake_without_a_bus_refuses(capsys):
    assert cli.main(["fake", "glance"]) == 2
    assert "refusing to guess a bus: pass --bus-address or --session" in capsys.readouterr().err


def test_check_without_a_target_is_a_usage_error(capsys):
    assert cli.main(["check", "glance"]) == 2
    assert "nothing to test" in capsys.readouterr().err
    assert cli.main(["check", "glance", "--session", "--env", "novalue"]) == 2


@pytest.mark.parametrize("kind", ["glance", "ambient", "assist", "bridge", "screensaver", "player"])
async def test_fake_serves_until_stopped(private_bus, connection, kind):
    from bigscreen_contract.launch import name_owner

    args = cli._parser().parse_args(
        [
            "fake",
            kind,
            "--bus-address",
            private_bus.address,
            "--name",
            "Other" if kind == "player" else "org.bigscreen.Elsewhere",
        ]
        if kind in ("player", "glance")
        else ["fake", kind, "--bus-address", private_bus.address]
    )
    stop = asyncio.Event()
    out = io.StringIO()
    task = asyncio.create_task(cli.serve_fake(args, stop, out))
    names = {
        "glance": "org.bigscreen.Elsewhere",
        "ambient": "org.bigscreen.Ambient",
        "assist": "org.bigscreen.Assist",
        "bridge": "org.bigscreen.Bridge",
        "screensaver": "org.freedesktop.ScreenSaver",
        "player": "org.mpris.MediaPlayer2.Other",
    }
    try:
        for _ in range(100):
            if await name_owner(connection, names[kind]):
                break
            await asyncio.sleep(0.02)
        assert await name_owner(connection, names[kind])
    finally:
        stop.set()
        await task
    assert "serving" in out.getvalue()


def test_run_fake_reports_a_taken_name(private_bus, monkeypatch, capsys):
    async def taken(args, stop, out):
        from bigscreen_contract.fakes.service import NameTaken

        raise NameTaken("org.bigscreen.Glance already has an owner")

    monkeypatch.setattr(cli, "serve_fake", taken)
    assert cli.main(["fake", "glance", "--session"]) == 1
    assert "already has an owner" in capsys.readouterr().err


def test_run_fake_stops_on_sigterm(private_bus, monkeypatch, capsys):
    import os
    import signal
    import threading

    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", private_bus.address)
    threading.Timer(1.0, os.kill, (os.getpid(), signal.SIGTERM)).start()
    assert cli.main(["fake", "assist", "--session"]) == 0
    assert "serving a fake assist" in capsys.readouterr().out


async def wait_for_name(address, name):
    from bigscreen_contract.fakes.service import connect
    from bigscreen_contract.launch import name_owner

    bus = await connect(address)
    for _ in range(250):
        if await name_owner(bus, name):
            break
        await asyncio.sleep(0.02)
    bus.disconnect()


def junit_cases(path):
    root = ET.parse(path).getroot()
    return {case.get("name"): case for case in root.iter("testcase")}


def test_check_against_a_launched_fake_passes(tmp_path):
    report = tmp_path / "contract.xml"
    status = cli.main(
        [
            "check",
            "glance",
            "--launch",
            f"{FAKE} glance --session --trusted-origin http://127.0.0.1:9",
            "--trusted-origin",
            "http://127.0.0.1:9",
            "--junitxml",
            str(report),
            "--env",
            "X_CONTRACT=1",
        ]
    )
    assert status == 0
    cases = junit_cases(report)
    assert len(cases) == len(select("glance"))
    single = cases["test_contract[c1.single-instance]"]
    assert single.find("skipped") is None and single.find("failure") is None


def test_check_against_a_mutant_fails(tmp_path):
    report = tmp_path / "contract.xml"
    status = cli.main(
        [
            "check",
            "ambient",
            "--launch",
            f"{sys.executable} {PROCS / 'serve_mutant.py'} NextWhenIdleSucceeds",
            "--junitxml",
            str(report),
            "-k",
            "a3",
            "-v",
        ]
    )
    assert status == 1
    failed = [name for name, case in junit_cases(report).items() if case.find("failure") is not None]
    assert failed == ["test_contract[a3.start-stop]"]


def test_single_instance_catches_a_second_copy_taking_the_name(tmp_path):
    report = tmp_path / "contract.xml"
    status = cli.main(
        [
            "check",
            "ambient",
            "--launch",
            f"{sys.executable} {PROCS / 'serve_mutant.py'} steal",
            "--junitxml",
            str(report),
            "-k",
            "single-instance",
        ]
    )
    assert status == 1
    case = junit_cases(report)["test_contract[c1.single-instance]"]
    assert "took the bus name from the first" in case.find("failure").get("message")


def test_check_against_a_running_fake_on_a_given_bus(tmp_path, private_bus):
    import subprocess

    env = private_bus.environment()
    process = subprocess.Popen([*FAKE.split(), "assist", "--session"], env=env)
    try:
        asyncio.run(wait_for_name(private_bus.address, "org.bigscreen.Assist"))
        report = tmp_path / "contract.xml"
        status = cli.main(
            [
                "check",
                "assist",
                "--bus-address",
                private_bus.address,
                "--no-bridge",
                "--no-lock",
                "--junitxml",
                str(report),
                "-k",
                "c1.get-state or s9.lock or c1.single",
            ]
        )
        assert status == 0
        cases = junit_cases(report)
        assert (
            cases["test_contract[s9.lock]"]
            .find("skipped")
            .get("message")
            .endswith("turned off with --no-lock")
        )
        assert "--launch" in cases["test_contract[c1.single-instance]"].find("skipped").get("message")
    finally:
        process.terminate()
        process.wait()


def test_setup_errors_end_the_run(tmp_path, capsys):
    status = cli.main(
        [
            "check",
            "assist",
            "--launch",
            f"{sys.executable} -c 'import sys; sys.exit(7)'",
            "--launch-timeout",
            "3",
        ]
    )
    assert status == 3
    assert "exited with status 7" in capsys.readouterr().out


def test_module_entry_point(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["bigscreen-contract", "list", "ambient"])
    with pytest.raises(SystemExit) as stopped:
        runpy.run_module("bigscreen_contract", run_name="__main__")
    assert stopped.value.code == 0 and "a3.configure" in capsys.readouterr().out


@pytest.mark.parametrize(
    "options",
    [[], ["--contract-component", "toaster"], ["--contract-component", "glance", "--contract-env", "bad"]],
)
def test_plugin_usage_errors(options, capsys):
    import pytest as runner

    args = cli.check_arguments(cli._parser().parse_args(["check", "glance", "--session"]))
    base = [a for a in args if a not in ("--contract-component", "glance", "--contract-session")]
    # a usage error raised while collecting ends the run before any check
    assert runner.main([*base, *options]) == runner.ExitCode.INTERRUPTED
    assert "UsageError" in capsys.readouterr().out
