import asyncio
import sys
from pathlib import Path

import pytest

from bigscreen_contract.launch import Launcher, LaunchFailed, name_owner

PROCS = Path(__file__).resolve().parents[1] / "fixtures" / "procs"
NAME = "org.bigscreen.Probe"


@pytest.fixture
def logs(tmp_path):
    return tmp_path


@pytest.fixture
def launcher(private_bus, logs):
    def make(script, *args, **kw):
        return Launcher([sys.executable, str(PROCS / script), *args], private_bus.environment(), logs, **kw)

    return make


async def test_launch_waits_for_the_name(connection, launcher):
    process = launcher("owns_name.py", NAME)
    await process.start(connection, NAME)
    assert await name_owner(connection, NAME) is not None
    assert await process.stop() == 0
    assert "owning" in process.tail()


async def test_launch_failure_carries_stderr(connection, launcher):
    process = launcher("exits_at_once.py")
    with pytest.raises(LaunchFailed, match="exited with status 4") as failure:
        await process.start(connection, NAME)
    text = str(failure.value)
    assert "line 49" in text and "line 9\n" not in text  # the last 40 lines only


async def test_launch_timeout_stops_the_process(connection, launcher):
    process = launcher("ignores_sigterm.py", grace=0.2)
    with pytest.raises(LaunchFailed, match="did not own"):
        await process.start(connection, NAME, timeout=0.5)
    assert process.process.returncode is not None


async def test_a_missing_program_is_reported(connection, private_bus, logs):
    process = Launcher(["/nonexistent/program"], private_bus.environment(), logs)
    with pytest.raises(LaunchFailed, match="cannot start /nonexistent/program"):
        await process.start(connection, NAME)
    assert process.tail() == ""
    assert Launcher(["x"], {}, logs / "unused").tail() == ""  # nothing started yet


def test_an_empty_command_is_refused(logs):
    with pytest.raises(ValueError):
        Launcher([], {}, logs)


async def test_stop_sends_sigterm_then_kills(connection, launcher, logs):
    process = launcher("ignores_sigterm.py", grace=0.3)
    with pytest.raises(LaunchFailed):
        await process.start(connection, NAME, timeout=0.5)
    assert await Launcher(["x"], {}, logs).stop() == 0
    process = launcher("ignores_sigterm.py", grace=0.3)
    process.process = await process._spawn(process.log)
    await asyncio.sleep(0.3)
    assert await process.stop() == -9


async def test_second_instance_exit_status(connection, launcher):
    process = launcher("owns_name.py", NAME)
    await process.start(connection, NAME)
    assert await process.start_second() == 3
    hanging = launcher("ignores_sigterm.py")
    assert await hanging.start_second(wait=0.3) == -1
    watched = []

    async def watch():
        watched.append(1)
        if len(watched) == 3:
            raise RuntimeError("stop watching")

    with pytest.raises(RuntimeError):
        await hanging.start_second(wait=5, watch=watch)
    assert len(watched) == 3
    await process.stop()
