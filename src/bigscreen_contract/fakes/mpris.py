"""A minimal MPRIS player, for tests of media interruptions (section 5)."""

from typing import Any

from dbus_next import Variant
from dbus_next.aio import MessageBus
from dbus_next.constants import PropertyAccess
from dbus_next.service import ServiceInterface, dbus_property, method

from .service import own

PATH = "/org/mpris/MediaPlayer2"


class _Root(ServiceInterface):
    def __init__(self, player: "FakePlayer") -> None:
        super().__init__("org.mpris.MediaPlayer2")
        self.player = player

    @dbus_property(access=PropertyAccess.READ)
    def Identity(self) -> "s":
        return self.player.name


class _Player(ServiceInterface):
    def __init__(self, player: "FakePlayer") -> None:
        super().__init__("org.mpris.MediaPlayer2.Player")
        self.player = player

    @method()
    def Play(self):
        self.player._command("Play", "Playing")

    @method()
    def Pause(self):
        self.player._command("Pause", "Paused")

    @method()
    def PlayPause(self):
        following = "Paused" if self.player.status == "Playing" else "Playing"
        self.player._command("PlayPause", following)

    @method()
    def Stop(self):
        self.player._command("Stop", "Stopped")

    @dbus_property(access=PropertyAccess.READ)
    def PlaybackStatus(self) -> "s":
        return self.player.status

    @dbus_property(access=PropertyAccess.READ)
    def Metadata(self) -> "a{sv}":
        return self.player.metadata()

    @dbus_property(access=PropertyAccess.READ)
    def CanPause(self) -> "b":
        return True

    @dbus_property(access=PropertyAccess.READ)
    def CanPlay(self) -> "b":
        return True

    @dbus_property(access=PropertyAccess.READ)
    def CanControl(self) -> "b":
        return True


class FakePlayer:
    def __init__(
        self, bus: MessageBus, name: str, *, status: str = "Playing", track: str = "track-1"
    ) -> None:
        self.bus = bus
        self.name = name
        self.status = status
        self.track = track
        self.calls: list[str] = []
        self._player = _Player(self)
        self._root = _Root(self)

    @property
    def bus_name(self) -> str:
        return f"org.mpris.MediaPlayer2.{self.name}"

    async def start(self) -> "FakePlayer":
        self.bus.export(PATH, self._root)
        self.bus.export(PATH, self._player)
        await own(self.bus, self.bus_name)
        return self

    def metadata(self) -> dict[str, Variant]:
        return {
            "mpris:trackid": Variant("o", f"/org/fake/track/{self.track.replace('-', '_')}"),
            "xesam:title": Variant("s", self.track),
            "xesam:url": Variant("s", f"file:///fake/{self.track}"),
        }

    def _command(self, member: str, status: str) -> None:
        self.calls.append(member)
        self.set_status(status)

    def set_status(self, status: str) -> None:
        if status != self.status:
            self.status = status
            self._player.emit_properties_changed({"PlaybackStatus": status})

    def set_track(self, track: str) -> None:
        self.track = track
        changed: dict[str, Any] = {"Metadata": self.metadata()}
        self._player.emit_properties_changed(changed)
