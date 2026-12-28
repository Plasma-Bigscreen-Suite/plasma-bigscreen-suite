"""Key presses for a Qt program that runs without a display.

Qt's `evdevkeyboard` plugin reads the events of an input device and gives them to the window with the
focus, on any platform. Here its "device" is a pipe of the test, so no input device of the machine is
opened. The plugin takes only paths that begin with `/dev/`, and with none it would look for the real
keyboards: hence the detour in the path, and the check.
"""

from __future__ import annotations

import os
import struct
from pathlib import Path

EVENT = struct.Struct("llHHi")  # struct input_event: seconds, microseconds, type, code, value
EV_SYN, EV_KEY = 0, 1
CODES = {"back": 1, "ok": 28, "up": 103, "left": 105, "right": 106, "down": 108}  # linux/input-event-codes.h


class Keyboard:
    def __init__(self, pipe: Path) -> None:
        os.mkfifo(pipe, 0o600)
        self._pipe = os.open(pipe, os.O_RDWR | os.O_NONBLOCK)  # both ways: it opens without a reader
        device = f"/dev/..{pipe.resolve()}"
        assert Path(device).samefile(pipe) and not set(device) & set(":,"), device
        self.environment = {"QT_QPA_GENERIC_PLUGINS": f"evdevkeyboard:{device}"}

    def press(self, *names: str) -> None:
        """Each key pressed and let go."""
        for name in names:
            for value in (1, 0):
                os.write(self._pipe, EVENT.pack(0, 0, EV_KEY, CODES[name], value))
                os.write(self._pipe, EVENT.pack(0, 0, EV_SYN, 0, 0))

    def close(self) -> None:
        os.close(self._pipe)
