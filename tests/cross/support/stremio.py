"""A stand-in for Stremio TV: its control hook and its MPRIS player over one film.

It behaves as Stremio TV 0.15 does towards the bridge (contracts.md section 5, "The application"): a
plain pause keeps the sound output, `pause` with `release_audio` answers once it is closed (or 2.5
seconds later, still open), and only playing opens it again. It plays nothing and opens no device:
`audio_open` is a variable here, so nothing in these tests says what a real device or receiver does.

No `from __future__ import annotations`: dbus-next reads the signature strings.
"""

import asyncio
import json
import time
from collections.abc import Callable

from dbus_next import Message, MessageType, Variant
from dbus_next.aio import MessageBus
from dbus_next.service import ServiceInterface, method, signal

from bigscreen_contract.fakes.mpris import FakePlayer
from bigscreen_contract.fakes.service import own

APPLICATION = "io.github.shreyasajj.StremioTV"
BUS_NAME = f"{APPLICATION}.Control"
OBJECT_PATH = "/io/github/shreyasajj/StremioTV/Control"
ROOT = "org.mpris.MediaPlayer2"
RELEASE_TIME = 2.5  # seconds the application gives its player to close the output
WINDOW = {"id": "stremio", "desktop": APPLICATION, "resource": APPLICATION, "class": APPLICATION}
TITLE = "A Film"
POSITION, DURATION = 725, 3600  # seconds


class _Control(ServiceInterface):
    def __init__(self, film: "FakeStremio") -> None:
        super().__init__(BUS_NAME)
        self.film = film

    @method()
    async def Execute(self, request: "s") -> "s":
        return json.dumps(await self.film.execute(json.loads(request)))

    @signal()
    def StateChanged(self):
        pass


class FakeStremio(FakePlayer):
    """`commands` has what came through the control hook and `calls` what came through MPRIS; `played`
    is when the film went on, whoever asked for it, and `audio` is every (time, open) of the sound
    output. `asked` is every command with its time and who sent it (the unique name on the bus): "hook
    pause", "mpris Play". Times are `time.time()`.

    With `trails` it is an application like VacuumTube instead: its control hook publishes what it does
    only that many seconds after a change, announces nothing and knows nothing of the sound output, while
    its MPRIS player announces each change at once."""

    def __init__(self, bus: MessageBus, *, status: str = "Playing", trails: float = 0.0) -> None:
        super().__init__(bus, APPLICATION, status=status, track=TITLE)
        self.trails = trails
        self._shown = status  # what the control hook says
        self._publishing: asyncio.TimerHandle | None = None
        self.audio_open = True
        self.closes_after: float | None = 0.0  # seconds; None: it never lets go
        self.commands: list[tuple[str, dict[str, object]]] = []
        self.asked: list[tuple[float, str, str]] = []
        self.said: list[tuple[float, str]] = []  # each state the hook gave, "playing" or "paused"
        self.on_read: Callable[[], None] | None = None  # called as its state is asked for, before it answers
        self.held: asyncio.Event | None = None  # it answers `get_state` after this, with the state it had
        self.played: list[float] = []
        self.audio: list[tuple[float, bool]] = [(time.time(), True)]
        self._control = _Control(self)
        self._busy = False
        self._controlled = False

    async def start(self, *, control: bool = True) -> "FakeStremio":
        """`control` false: only the MPRIS player, as while the application starts."""
        self.bus.add_message_handler(self._heard)
        await super().start()
        if control:
            await self.start_control()
        return self

    async def start_control(self) -> None:
        self._controlled = True
        self.bus.export(OBJECT_PATH, self._control)
        await own(self.bus, BUS_NAME)

    def _heard(self, message: Message) -> None:
        """Notes who asks for what; the exported objects answer."""
        if message.message_type != MessageType.METHOD_CALL:
            return
        if message.interface == f"{ROOT}.Player":
            self.asked.append((time.time(), message.sender, f"mpris {message.member}"))
        elif message.interface == BUS_NAME and message.member == "Execute":
            command = json.loads(message.body[0])["command"]
            if command != "get_state":
                self.asked.append((time.time(), message.sender, f"hook {command}"))
            elif self.on_read:
                self.on_read()
        elif (
            self.on_read
            and not self._controlled
            and message.member == "GetAll"
            and message.body == [f"{ROOT}.Player"]
        ):
            self.on_read()

    # --- what the film does -------------------------------------------------------------------

    def set_status(self, status: str) -> None:
        """Also what the viewer does in the application itself, with the remote."""
        if status == "Playing" and self.status != "Playing":
            self.played.append(time.time())
        changed = status != self.status
        super().set_status(status)
        if not self.trails:
            self._shown = status
        elif changed and self._publishing is None:
            self._publishing = asyncio.get_running_loop().call_later(self.trails, self._publish)
        if status == "Playing":
            self._set_audio(True)
        elif changed:
            self._announce()

    def _publish(self) -> None:
        self._publishing, self._shown = None, self.status

    def _announce(self) -> None:
        if not self.trails:
            self._control.StateChanged()

    def _set_audio(self, is_open: bool) -> None:
        self.audio_open = is_open
        self.audio.append((time.time(), is_open))
        self._announce()

    def held_audio_at(self, at: float) -> bool:
        """Whether the film had the sound output at that time."""
        return [is_open for when, is_open in self.audio if when <= at][-1]

    async def _release(self) -> None:
        after = RELEASE_TIME if self.closes_after is None else min(self.closes_after, RELEASE_TIME)
        await asyncio.sleep(after)
        if after == self.closes_after and self.status != "Playing":
            self._set_audio(False)

    def metadata(self) -> dict[str, Variant]:
        """The same film as the control hook reports. The track is an object path: no spaces."""
        return {
            "mpris:trackid": Variant("o", "/io/github/shreyasajj/StremioTV/track/1"),
            "mpris:length": Variant("x", DURATION * 1_000_000),
            "xesam:title": Variant("s", self.track),
        }

    # --- the control hook ---------------------------------------------------------------------

    def state(self) -> dict[str, object]:
        media = {
            "state": self._shown.lower(),
            "type": "movie",
            "content_id": "tt0000001",
            "title": self.track,
            "position": POSITION,
            "duration": DURATION,
        }
        capabilities = ["play", "pause", "stop", "seek"]
        if not self.trails:
            media["audio_open"] = self.audio_open
            capabilities.append("release_audio")
        return {
            "protocol": 1,
            "ready": True,
            "content_types": ["movie", "series", "episode"],
            "capabilities": capabilities,
            "media": media,
        }

    async def execute(self, request: dict[str, object]) -> dict[str, object]:
        request = dict(request)
        request_id, command = request.pop("id"), request.pop("command")
        if command == "get_state":
            state = self.state()
            self.said.append((time.time(), state["media"]["state"]))
            if self.held:
                await self.held.wait()
            return {"id": request_id, "ok": True, "result": state}
        if command not in ("play", "pause") or self._busy:
            code = "busy" if self._busy else "unsupported"
            return {"id": request_id, "ok": False, "error": {"code": code, "message": command}}
        self.commands.append((command, request))
        self._busy = True
        try:
            self.set_status("Playing" if command == "play" else "Paused")
            if request.get("release_audio"):
                await self._release()
        finally:
            self._busy = False
        result = {"command": command, "audio_open": self.audio_open}
        return {"id": request_id, "ok": True, "result": result}
