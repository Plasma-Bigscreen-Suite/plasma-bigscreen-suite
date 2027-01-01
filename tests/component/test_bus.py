import os
import stat
from pathlib import Path

import pytest

from bigscreen_contract.bus import BusUnavailable, PrivateBus, child_environment
from bigscreen_contract.launch import name_owner


async def test_two_private_buses_are_separate(private_bus, connection):
    async with PrivateBus() as other:
        assert other.address != private_bus.address
        second = await other.connect()
        await connection.request_name("org.bigscreen.Probe")
        assert await name_owner(connection, "org.bigscreen.Probe") == connection.unique_name
        assert await name_owner(second, "org.bigscreen.Probe") is None
        second.disconnect()


async def test_the_config_has_no_service_directories(private_bus):
    config = (private_bus.directory / "bus.conf").read_text()
    assert "servicedir" not in config and "standard_session" not in config
    assert f"unix:dir={private_bus.directory}" in config


def test_child_environment_is_scrubbed(tmp_path):
    base = {"WAYLAND_DISPLAY": "wayland-0", "DISPLAY": ":0", "DBUS_SESSION_BUS_ADDRESS": "real", "KEEP": "1"}
    env = child_environment("unix:path=/x", tmp_path, {"EXTRA": "2", "KEEP": "3"}, base=base)
    assert "WAYLAND_DISPLAY" not in env and "DISPLAY" not in env
    assert env["DBUS_SESSION_BUS_ADDRESS"] == "unix:path=/x" and env["QT_QPA_PLATFORM"] == "offscreen"
    assert env["EXTRA"] == "2" and env["KEEP"] == "3"
    for variable in ("HOME", "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME"):
        folder = Path(env[variable])
        assert folder.is_dir() and folder.is_relative_to(tmp_path)
        assert stat.S_IMODE(folder.stat().st_mode) == 0o700


async def test_the_bus_environment_uses_its_own_runtime_dir(private_bus):
    env = private_bus.environment({"A": "b"})
    assert env["XDG_RUNTIME_DIR"] == str(private_bus.runtime_dir) and env["A"] == "b"
    assert env["DBUS_SESSION_BUS_ADDRESS"] == private_bus.address
    assert "WAYLAND_DISPLAY" not in private_bus.environment()


async def test_missing_dbus_daemon_is_reported(monkeypatch):
    monkeypatch.setenv("PATH", "")
    with pytest.raises(BusUnavailable, match="dbus-daemon is not installed"):
        async with PrivateBus():
            pass


async def test_a_daemon_that_prints_no_address_is_reported(tmp_path):
    fake = tmp_path / "silent-daemon"
    fake.write_text("#!/bin/sh\nexit 0\n")
    fake.chmod(0o755)
    with pytest.raises(BusUnavailable, match="printed no address"):
        async with PrivateBus(daemon=str(fake)):
            pass


async def test_a_daemon_that_hangs_is_reported(tmp_path):
    fake = tmp_path / "slow-daemon"
    fake.write_text("#!/bin/sh\nexec sleep 30\n")
    fake.chmod(0o755)
    with pytest.raises(BusUnavailable):
        async with PrivateBus(daemon=str(fake), start_timeout=0.2):
            pass


async def test_the_directory_is_removed_on_exit():
    async with PrivateBus() as bus:
        directory = bus.directory
        assert directory.is_dir()
        pid = bus.process.pid
    assert not directory.exists()
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


async def test_a_bus_that_never_started_removes_nothing(monkeypatch):
    """Else it would be the working directory. The removal is only recorded here."""
    removed = []
    monkeypatch.setattr("bigscreen_contract.bus.shutil.rmtree", lambda path, **_: removed.append(path))
    await PrivateBus().__aexit__(None, None, None)
    with pytest.raises(BusUnavailable):
        await PrivateBus(daemon="no-such-dbus-daemon").__aenter__()
    assert removed == []
    with pytest.raises(BusUnavailable, match="not started"):
        PrivateBus().environment()
