"""A stand-in for KWin's scripting interface, as the bridge uses it (bigscreen_bridge/kwin.py).

The bridge loads its window monitor (kwin/monitor.js) with `loadScript(path, name)` and `start()`,
and the script then reports the window list with `org.bigscreen.Bridge.ReportWindows`. Before it
starts or focuses an application, it loads a second script in the same way, which brings the list once
with `RefreshWindows` and the number in the script's name. This fake runs no script: at `start()` it
sends the windows it was given (none by default), as each loaded script that has not run yet would.

No `from __future__ import annotations`: dbus-next reads the signature strings.
"""

import asyncio
import json

from dbus_next import Message
from dbus_next.aio import MessageBus
from dbus_next.service import ServiceInterface, method

from bigscreen_contract.fakes.service import own

REFRESH = "bigscreen-bridge-refresh-"


class _Scripting(ServiceInterface):
    def __init__(self, kwin: "FakeKWin") -> None:
        super().__init__("org.kde.kwin.Scripting")
        self.kwin = kwin

    @method(name="loadScript")
    def load_script(self, path: "s", name: "s") -> "i":
        self.kwin.loaded[name] = path
        self.kwin.waiting.append(name)
        return len(self.kwin.loaded)

    @method(name="unloadScript")
    def unload_script(self, name: "s") -> "b":
        return self.kwin.loaded.pop(name, None) is not None

    @method(name="start")
    def start(self):
        for name in self.kwin.waiting:
            request = [name.removeprefix(REFRESH)] if name.startswith(REFRESH) else []
            asyncio.get_running_loop().create_task(self.kwin.report(*request))
        self.kwin.waiting.clear()


class FakeKWin:
    def __init__(self, bus: MessageBus) -> None:
        self.bus = bus
        self.loaded: dict[str, str] = {}
        self.waiting: list[str] = []  # loaded, not started
        self.windows: list[dict[str, object]] = []

    async def start(self) -> "FakeKWin":
        self.bus.export("/Scripting", _Scripting(self))
        await own(self.bus, "org.kde.KWin")
        return self

    async def report(self, *request: str) -> None:
        await self.bus.call(
            Message(
                destination="org.bigscreen.Bridge",
                path="/org/bigscreen/Bridge",
                interface="org.bigscreen.Bridge",
                member="RefreshWindows" if request else "ReportWindows",
                signature="s" * (1 + len(request)),
                body=[json.dumps(self.windows), *request],
            )
        )
