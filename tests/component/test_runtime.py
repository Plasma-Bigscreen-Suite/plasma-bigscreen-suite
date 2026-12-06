import pytest

from bigscreen_contract.fakes.bridge import FakeBridge
from bigscreen_contract.fakes.screensaver import FakeScreenSaver
from bigscreen_contract.registry import load
from bigscreen_contract.runtime import Options, Runtime, SetupError, parse_env


def test_option_rules():
    with pytest.raises(SetupError, match="unknown component"):
        Runtime(Options("toaster", session=True))
    with pytest.raises(SetupError, match="not both"):
        Runtime(Options("glance", bus_address="x", session=True))
    with pytest.raises(SetupError, match="nothing to test"):
        Runtime(Options("glance"))
    assert parse_env(["A=1", "B=x=y"]) == {"A": "1", "B": "x=y"}
    with pytest.raises(SetupError):
        parse_env(["=1"])


def test_session_without_an_address(monkeypatch):
    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS", raising=False)
    with pytest.raises(SetupError, match="needs DBUS_SESSION_BUS_ADDRESS"):
        Runtime(Options("glance", session=True)).start()


def test_a_bus_that_cannot_be_reached():
    with pytest.raises(SetupError, match="cannot connect"):
        Runtime(Options("glance", bus_address="unix:path=/nonexistent/bus")).start()


def test_no_dbus_daemon(monkeypatch):
    monkeypatch.setenv("PATH", "")
    with pytest.raises(SetupError, match="no private bus"):
        Runtime(Options("glance", launch=["x"])).start()


def test_a_component_that_is_not_there(private_bus):
    with pytest.raises(SetupError, match="has no owner"):
        Runtime(Options("glance", bus_address=private_bus.address)).start()


async def test_peers_already_on_the_bus_are_reported(private_bus, connection):
    import asyncio
    import sys

    await FakeScreenSaver(connection).start()
    await FakeBridge(connection).start()
    runtime = Runtime(
        Options(
            "assist",
            launch=[sys.executable, "-m", "bigscreen_contract", "fake", "assist", "--session"],
            bus_address=private_bus.address,
        )
    )
    target = await asyncio.to_thread(runtime.start)
    try:
        assert target.reasons == {
            "lock": "org.freedesktop.ScreenSaver already has an owner on this bus",
            "bridge": "org.bigscreen.Bridge already has an owner on this bus",
        }
        result = await asyncio.to_thread(runtime.run, load()["s9.lock"])
        assert result.status == "skipped" and "already has an owner" in result.detail
        assert runtime.scratch is not None and runtime.scratch.is_dir()
    finally:
        await asyncio.to_thread(runtime.stop)
    assert not runtime.scratch.exists()


def test_the_component_log_is_removed_with_the_session():
    import sys

    runtime = Runtime(
        Options("assist", launch=[sys.executable, "-m", "bigscreen_contract", "fake", "assist", "--session"])
    )
    runtime.start()
    try:
        assert runtime.launcher.log.parent == runtime.scratch and runtime.launcher.log.exists()
    finally:
        runtime.stop()
    assert not runtime.scratch.exists()


def test_a_failed_launch_leaves_no_files():
    import sys

    runtime = Runtime(Options("assist", launch=[sys.executable, "-c", "raise SystemExit(4)"]))
    with pytest.raises(SetupError, match="exited with status 4"):
        runtime.start()
    assert runtime.scratch is not None and not runtime.scratch.exists()
