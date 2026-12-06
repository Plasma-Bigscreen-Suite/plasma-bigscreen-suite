"""A stand-in for KWin's scripting interface, as the bridge uses it (bigscreen_bridge/kwin.py).

The bridge loads its window monitor (kwin/monitor.js) with `loadScript(path, name)` and `start()`,
and the script then reports the window list with `org.bigscreen.Bridge.ReportWindows`. This fake
runs no script: after each `start()` it reports the windows it was given (none by default), as
monitor.js would.

No `from __future__ import annotations`: dbus-next reads the signature strings.
"""

import asyncio
import json

from dbus_next import Message
from dbus_next.aio import MessageBus
from dbus_next.service import ServiceInterface, method

from bigscreen_contract.fakes.service import own


class _Scripting(ServiceInterface):
    def __init__(self, kwin: "FakeKWin") -> None:
        super().__init__("org.kde.kwin.Scripting")
        self.kwin = kwin

    @method(name="loadScript")
    def load_script(self, path: "s", name: "s") -> "i":
        self.kwin.loaded[name] = path
        return len(self.kwin.loaded)

    @method(name="unloadScript")
    def unload_script(self, name: "s") -> "b":
        return self.kwin.loaded.pop(name, None) is not None

    @method(name="start")
    def start(self):
        asyncio.get_running_loop().create_task(self.kwin.report())


class FakeKWin:
    def __init__(self, bus: MessageBus) -> None:
        self.bus = bus
        self.loaded: dict[str, str] = {}
        self.windows: list[dict[str, object]] = []

    async def start(self) -> "FakeKWin":
        self.bus.export("/Scripting", _Scripting(self))
        await own(self.bus, "org.kde.KWin")
        return self

    async def report(self) -> None:
        await self.bus.call(
            Message(
                destination="org.bigscreen.Bridge",
                path="/org/bigscreen/Bridge",
                interface="org.bigscreen.Bridge",
                member="ReportWindows",
                signature="s",
                body=[json.dumps(self.windows)],
            )
        )
