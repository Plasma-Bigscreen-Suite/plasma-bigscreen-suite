"""One television for one test: the real bridge and the real components on private buses.

Everything runs as the components' own programs from their builds (support/builds.py), with:
- a private session bus and a private "system" bus (`DBUS_SYSTEM_BUS_ADDRESS`), both the kit's
  `PrivateBus`, whose config lists no service folders, so nothing installed is ever activated;
- a throwaway HOME and XDG folders (`HOME`, `XDG_RUNTIME_DIR`, `XDG_CONFIG_HOME`, `XDG_DATA_HOME`,
  `XDG_CACHE_HOME`, `XDG_STATE_HOME`) under one temporary folder;
- no display: `WAYLAND_DISPLAY` and `DISPLAY` removed, `QT_QPA_PLATFORM=offscreen`;
- `PATH` = support/bin only, stand-ins that record their arguments and reach nothing;
- the fake screen saver, a fake KWin scripting interface, fake MPRIS players, the fake Home
  Assistant WebSocket client and camera server on 127.0.0.1.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import secrets
import shutil
import signal
import socket
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from dbus_next import Message, MessageType
from dbus_next.aio import MessageBus

from bigscreen_contract.bus import PrivateBus, child_environment
from bigscreen_contract.client import Target
from bigscreen_contract.fakes.bridge import FakeBridge
from bigscreen_contract.fakes.mpris import FakePlayer
from bigscreen_contract.fakes.screensaver import FakeScreenSaver
from bigscreen_contract.fakes.service import own
from bigscreen_contract.launch import Launcher, name_owner
from bigscreen_contract.spec import SPECS

from .builds import Built
from .calls import BridgeCalls
from .camera import CameraServer
from .ha import FakeHomeAssistant
from .keys import Keyboard
from .kwin import FakeKWin
from .stremio import WINDOW, FakeStremio

HERE = Path(__file__).resolve().parent
BIN = HERE / "bin"
NAMES = {name: f"org.bigscreen.{name.capitalize()}" for name in ("glance", "ambient", "assist")}
REPOSITORY = {"glance": "plasma-glance", "ambient": "plasma-ambient", "assist": "plasma-assist"}
START_TIMEOUT = 60.0
FOLDERS = (
    "HOME",
    "XDG_RUNTIME_DIR",
    "XDG_CONFIG_HOME",
    "XDG_DATA_HOME",
    "XDG_CACHE_HOME",
    "XDG_STATE_HOME",
)


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class SilentPlayer:
    """`asked` is when it was asked for its state (`time.time()`); it never answers anything."""

    def __init__(self, bus: MessageBus) -> None:
        self.bus = bus
        self.asked: list[float] = []
        bus.add_message_handler(self._ignore)

    def _ignore(self, message: Message) -> bool:
        if message.message_type != MessageType.METHOD_CALL:
            return False
        if message.member == "GetAll" and message.body == ["org.mpris.MediaPlayer2.Player"]:
            self.asked.append(time.time())
        return True  # else dbus-next would answer with an error

    def leave(self) -> None:
        """Everyone who waits for an answer gets an error from the bus."""
        self.bus.disconnect()


class Television:
    def __init__(self, built: dict[str, Built]) -> None:
        self.built = built
        self.root = Path(tempfile.mkdtemp(prefix="bigscreen-cross-"))
        self.session = PrivateBus()
        self.system = PrivateBus()
        self.connections: list[MessageBus] = []
        self.processes: dict[str, Launcher] = {}
        self.players: dict[str, FakePlayer] = {}
        self.token = secrets.token_urlsafe(36)[:48]
        self.port = free_port()
        self.camera = CameraServer()
        self.ha: FakeHomeAssistant | None = None
        self.kit: MessageBus | None = None
        self.screensaver: FakeScreenSaver | None = None
        self.kwin: FakeKWin | None = None
        self.fifo = self.root / "ambient-idle"
        self.keyboard: Keyboard | None = None  # Glance's, see `plug_in`
        self.bridge_environment: dict[str, str] = {}
        self.launch = self.root / "launch"  # a pipe, see `install`
        self.assist_scenario: dict[str, Any] = {}  # fields of Assist's tests.fake_ha.Behaviour
        self.assist_environment: dict[str, str] = {}  # of Assist's stub audio tools (STUB_PLAY_EXIT, ...)

    # --- environment --------------------------------------------------------------------------

    def environment(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        env = child_environment(
            self.session.address,
            self.root / "television",
            {
                "PATH": f"{BIN}{os.pathsep}{self.python_folder()}",
                "DBUS_SYSTEM_BUS_ADDRESS": self.system.address,
                "CROSS_STUB_LOG": str(self.root / "stubs.log"),
                "QT_FORCE_STDERR_LOGGING": "1",  # into the component's log, not the machine's journal
                **(extra or {}),
            },
        )
        home = Path(env["HOME"])
        # Every program writes only inside this television's folder; refuse to start anything otherwise.
        for variable in FOLDERS:
            assert Path(env[variable]).resolve().is_relative_to(self.root.resolve()), variable
        assert "WAYLAND_DISPLAY" not in env and "DISPLAY" not in env and home.is_dir()
        return env

    def python_folder(self) -> Path:
        """A folder with only `python3` in it, for the stub tools that are Python scripts
        (`#!/usr/bin/env python3`), so PATH reaches no other program of the machine."""
        folder = self.root / "python"
        if not folder.is_dir():
            folder.mkdir()
            (folder / "python3").symlink_to(sys.executable)
        return folder

    async def connect(self) -> MessageBus:
        bus = await self.session.connect()
        self.connections.append(bus)
        return bus

    # --- starting -----------------------------------------------------------------------------

    async def start(self, components: tuple[str, ...] = ("glance", "ambient", "assist"), *, bridge=True):
        await self.session.__aenter__()
        await self.system.__aenter__()
        self.kit = await self.connect()
        self.screensaver = await FakeScreenSaver(await self.connect()).start()
        self.kwin = await FakeKWin(await self.connect()).start()
        await self.camera.start()
        os.mkfifo(self.fifo, 0o600)
        if bridge:
            await self.start_bridge()
        for name in components:
            await self.start_component(name)
        if self.ha is not None:
            # Home Assistant acts only on components its snapshot lists, as the integration does.
            await self.ha.until(
                lambda: set(components) <= snapshot_components(self.ha.snapshot),
                30,
                f"{', '.join(components)} in the bridge's snapshot",
            )
        return self

    async def _launch(self, key: str, argv: list[str], env: dict[str, str], bus_name: str) -> Launcher:
        logs = self.root / "logs" / key
        logs.mkdir(parents=True, exist_ok=True)
        launcher = Launcher(argv, env, logs)
        self.processes[key] = launcher
        await launcher.start(self.kit, bus_name, START_TIMEOUT)
        return launcher

    async def start_bridge(self) -> None:
        bridge = self.built["bigscreen-bridge"]
        env = self.environment(self.bridge_environment)
        folder = Path(env["XDG_CONFIG_HOME"]) / "bigscreen-bridge"
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        config = folder / "config.json"
        config.write_text(
            json.dumps(
                {
                    "token": self.token,
                    "device_id": "cross-test",
                    "name": "TV",
                    "host": "127.0.0.1",
                    "port": self.port,
                    "monitor_path": str(bridge.paths["monitor"]),
                }
            )
        )
        config.chmod(0o600)
        argv = [str(bridge.paths["program"]), "--config", str(config)]
        await self._launch("bridge", argv, env, "org.bigscreen.Bridge")
        self.ha = FakeHomeAssistant(self.port, self.token)
        self.ha.camera_origin = self.camera.origin
        await self.ha.connect()

    def component_command(self, name: str) -> tuple[list[str], dict[str, str]]:
        built = self.built[REPOSITORY[name]]
        if name == "glance":
            env = self.environment(self.keyboard.environment if self.keyboard else None)
            folder = Path(env["XDG_CONFIG_HOME"]) / "plasma-glance"
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "settings.json").write_text(json.dumps({"trusted_origins": [self.camera.origin]}))
            return [str(built.paths["program"])], env
        if name == "ambient":
            env = self.environment(
                {
                    "PLASMA_AMBIENT_ENDPOINTS": str(built.paths["endpoints"]),
                    "PLASMA_AMBIENT_IDLE_FIFO": str(self.fifo),
                }
            )
            return [str(built.paths["program"])], env
        # Assist with its own test doubles (support/assist_launch.py): its fake Home Assistant for
        # the voice pipeline and its stub audio tools, so nothing records or plays.
        env = self.environment(
            {
                "PYTHONPATH": str(built.source),
                "CROSS_ASSIST_SCENARIO": json.dumps(self.assist_scenario),
                **self.assist_environment,
            }
        )
        return [str(built.paths["python"]), str(HERE / "assist_launch.py")], env

    async def start_component(self, name: str) -> Launcher:
        argv, env = self.component_command(name)
        return await self._launch(name, argv, env, NAMES[name])

    async def start_fake_glance(self) -> Launcher:
        """The kit's reference Glance in place of the real one."""
        argv = [sys.executable, "-m", "bigscreen_contract", "fake", "glance", "--session"]
        argv += ["--trusted-origin", self.camera.origin]
        return await self._launch("glance", argv, self.environment(), NAMES["glance"])

    async def stop(self, key: str) -> int:
        return await self.processes.pop(key).stop()

    async def kill(self, key: str) -> None:
        """SIGKILL: the component dies without a word, as in a crash."""
        launcher = self.processes.pop(key)
        assert launcher.process is not None
        with contextlib.suppress(ProcessLookupError):
            os.killpg(launcher.process.pid, signal.SIGKILL)
        await launcher.process.wait()

    def freeze(self, key: str) -> None:
        """SIGSTOP: the process stays on the bus and answers nothing, as on a television that hangs."""
        self._signal(key, signal.SIGSTOP)

    def thaw(self, key: str) -> None:
        self._signal(key, signal.SIGCONT)

    def _signal(self, key: str, number: int) -> None:
        process = self.processes[key].process
        assert process is not None
        with contextlib.suppress(ProcessLookupError):
            os.killpg(process.pid, number)

    async def restart_bridge(self, *, crash: bool = False) -> None:
        """Another bridge process on the same configuration, and Home Assistant connected to it."""
        await (self.kill if crash else self.stop)("bridge")
        if self.ha is not None:
            await self.ha.close()
        await self.start_bridge()

    async def stand_in_bridge(self) -> FakeBridge:
        """The kit's fake bridge in place of the real one (`start(bridge=False)`)."""
        return await FakeBridge(await self.connect()).start()

    def install(self, application: str) -> None:
        """Before `start`: this Flatpak is installed. Once the bridge launches it (`launching`), the
        launch takes until `end_launch`, and fails."""
        os.mkfifo(self.launch, 0o600)
        self.bridge_environment = {
            "CROSS_FLATPAK_APP": application,
            "CROSS_FLATPAK_RUN": str(self.launch),
        }

    def plug_in(self) -> Keyboard:
        """Before `start`: the keys that the real Glance gets, as from the remote."""
        self.keyboard = Keyboard(self.root / "keys")
        return self.keyboard

    async def has_the_keyboard(self, times: int = 1) -> None:
        """Until the real Glance has mapped a surface that takes the keyboard for the `times`-th time. Its
        `State` comes before that (contracts.md section 9), and a key pressed too early goes nowhere."""
        log, deadline = self.processes["glance"].log, time.monotonic() + 10
        while log.read_text(errors="replace").count("surface exclusive") < times:
            assert time.monotonic() < deadline, "Glance mapped no surface with the keyboard"
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.5)  # the log line comes just before the window has the focus

    def launching(self) -> bool:
        log = self.root / "stubs.log"
        return log.is_file() and "flatpak run " in log.read_text()

    def end_launch(self) -> None:
        os.close(os.open(self.launch, os.O_WRONLY | os.O_NONBLOCK))

    async def silent_player(self) -> SilentPlayer:
        """An MPRIS player that hangs. Whoever reads it waits until it leaves, or gives up."""
        player = SilentPlayer(await self.connect())
        await own(player.bus, "org.mpris.MediaPlayer2.silent")
        return player

    async def bridge_calls(self) -> BridgeCalls:
        """From now on, what the components ask of the bridge."""
        return await BridgeCalls(await self.connect()).start()

    async def film(
        self, status: str = "Playing", *, control: bool = True, trails: float = 0.0
    ) -> FakeStremio:
        """Stremio TV's stand-in with a film, its window in front.

        With the real bridge, it returns once the bridge has read the film both ways. The bridge lists no
        MPRIS player of an application whose control hook is ready, so the player comes first and must be
        listed as Stremio TV's; only then comes the hook (unless `control` is false), which takes its
        place. Without that, "nothing was sent over MPRIS" would also hold for a player it cannot read.
        """
        film = FakeStremio(await self.connect(), status=status, trails=trails)
        await film.start(control=False)
        self.players["film"] = film
        assert self.kwin is not None
        self.kwin.windows = [{**WINDOW, "active": True}]
        real = "bridge" in self.processes
        if real:
            await self.kwin.report()
            await self._lists_film([(f"mpris:{film.bus.unique_name}", status.lower(), film.track)])
        if control:
            await film.start_control()
            if real:
                await self._lists_film([("app:stremio", status.lower(), film.track)])
        return film

    async def _lists_film(self, expected: list[tuple[str, str, str]]) -> None:
        def listed() -> list[tuple[str, str, str]]:
            sessions = [entry for entry in self.ha.snapshot["sessions"] if entry.get("app") == "stremio"]
            return [(entry["id"], entry["state"], entry["media"].get("title")) for entry in sessions]

        await self.ha.until(lambda: listed() == expected, 15, f"the bridge to list {expected}")

    def spoken(self) -> list[dict[str, Any]]:
        """Each start of Assist's stub `pw-play` (`at`: `time.time()`): the voice, had it been real."""
        log = self.root / "television" / "state" / "cross-assist" / "stubs.jsonl"
        lines = log.read_text().splitlines() if log.is_file() else []
        return [entry for entry in map(json.loads, lines) if entry["tool"] == "pw-play"]

    async def player(self, name: str, status: str = "Playing", track: str = "track-1") -> FakePlayer:
        player = await FakePlayer(await self.connect(), name, status=status, track=track).start()
        self.players[name] = player
        return player

    async def target(self, name: str) -> Target:
        """The kit's client for a running component, to read State and call Execute directly."""
        return await Target(await self.connect(), SPECS[name]).open()

    async def bridge(self, interface: str, member: str, signature: str = "", body=()) -> Any:
        """Call one method of the real bridge's local interfaces; its first return value."""
        assert self.kit is not None
        reply = await self.kit.call(
            Message(
                destination="org.bigscreen.Bridge",
                path="/org/bigscreen/Bridge",
                interface=f"org.bigscreen.Bridge.{interface}",
                member=member,
                signature=signature,
                body=list(body),
            )
        )
        assert reply.message_type == MessageType.METHOD_RETURN, (reply.error_name, reply.body)
        return reply.body[0] if reply.body else None

    async def owned(self, bus_name: str) -> bool:
        assert self.kit is not None
        return await name_owner(self.kit, bus_name) is not None

    async def lock(self, locked: bool) -> None:
        assert self.screensaver is not None
        self.screensaver.set_active(locked)

    def idle(self, idle: bool) -> None:
        """Tell Ambient's test idle source that the user is (not) idle."""
        descriptor = os.open(self.fifo, os.O_WRONLY | os.O_NONBLOCK)
        try:
            os.write(descriptor, b"idle\n" if idle else b"active\n")
        finally:
            os.close(descriptor)

    def logs(self) -> str:
        parts = []
        for path in sorted((self.root / "logs").glob("*/*.log")):
            text = path.read_text(errors="replace").splitlines()[-60:]
            parts.append(f"--- {path.parent.name}/{path.name}\n" + "\n".join(text))
        return "\n".join(parts)

    # --- stopping -----------------------------------------------------------------------------

    async def close(self) -> None:
        if self.ha is not None:
            await self.ha.close()
        # The components first, the bridge last, so it sees them leave.
        for key in sorted(self.processes, key=lambda key: key == "bridge"):
            self.thaw(key)
            with contextlib.suppress(Exception):
                await self.processes[key].stop()
        for bus in self.connections:
            with contextlib.suppress(Exception):
                bus.disconnect()
        if self.keyboard is not None:
            self.keyboard.close()
        await self.camera.close()
        await self.session.__aexit__(None, None, None)
        await self.system.__aexit__(None, None, None)
        await asyncio.sleep(0)
        shutil.rmtree(self.root, ignore_errors=True)


def snapshot_components(snapshot: dict[str, Any]) -> set[str]:
    return set((snapshot.get("components") or {}).keys())
