"""A stand-in for `org.freedesktop.ScreenSaver`: the lock state of section 9."""

from dbus_next.aio import MessageBus
from dbus_next.service import ServiceInterface, method, signal

from .service import SCREENSAVER, own

PATHS = ("/ScreenSaver", "/org/freedesktop/ScreenSaver")


class _ScreenSaver(ServiceInterface):
    def __init__(self, owner: "FakeScreenSaver") -> None:
        super().__init__(SCREENSAVER)
        self.owner = owner

    @method()
    def GetActive(self) -> "b":
        return self.owner.active

    @signal()
    def ActiveChanged(self, active: bool) -> "b":
        return active


class FakeScreenSaver:
    def __init__(self, bus: MessageBus) -> None:
        self.bus = bus
        self.active = False
        self._interfaces = [_ScreenSaver(self) for _ in PATHS]

    async def start(self) -> "FakeScreenSaver":
        for path, interface in zip(PATHS, self._interfaces, strict=True):
            self.bus.export(path, interface)
        try:
            await own(self.bus, SCREENSAVER)
        except Exception:
            for path in PATHS:
                self.bus.unexport(path)
            raise
        return self

    def set_active(self, active: bool) -> None:
        if active != self.active:
            self.active = active
            for interface in self._interfaces:
                interface.ActiveChanged(active)
