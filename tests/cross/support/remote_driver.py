"""The remote's button handling, run with the remote's own code from its checkout.

Started by the tests with the python of the remote's build (support/builds.py), on the private
session bus: `python remote_driver.py CONFIG.toml`. It wires the same parts as the remote's daemon
(bigscreen_remote/daemon.py: `load`, `SessionCalls`, `BusStates`, `ActionRunner`, `Router`)
but reads key presses from stdin instead of an input device, and keys it would pass through to
the system are only recorded. Nothing is sent to the real input devices, the TV's CEC bus or the
real session bus.

stdin lines: `press KEY_NAME` (a press and a release), `state NAME`.
stdout lines: `ready`, then one answer per line: `pressed forwarded=<n>`, `state <value>`.
"""

import asyncio
import os
import sys
import time
from pathlib import Path

from bigscreen_remote import keycodes
from bigscreen_remote.actions import ActionRunner
from bigscreen_remote.adapters.bus_calls import SessionCalls
from bigscreen_remote.adapters.states import BusStates
from bigscreen_remote.config import load
from bigscreen_remote.ports import InputEvent
from bigscreen_remote.router import PRESS, RELEASE, Router

try:
    from dbus_fast.aio import MessageBus  # the remote's own library, from 0.11.5 on
except ImportError:
    from dbus_next.aio import MessageBus


class Recorder:
    """Keys the remote would pass through to the system, and everything the TV is asked."""

    def __init__(self):
        self.events = []

    def write(self, event):
        self.events.append(event)

    def press(self, code):
        self.events.append(("press", code))

    def release(self, code):
        self.events.append(("release", code))

    def gate(self):
        return False

    def volume(self, step):
        self.events.append(("volume", step))

    def send(self, command):
        self.events.append(("cec", command))


class Apps:
    active_app = None


class Clock:
    def now(self):
        return time.monotonic()

    def call_later(self, delay, fn):
        return asyncio.get_running_loop().call_later(delay, fn)


class Commands:
    def start(self, argv, *, timeout_s, owner):
        return False


async def main(config_path):
    config = load(Path(config_path))
    bus = await MessageBus(bus_address=os.environ["DBUS_SESSION_BUS_ADDRESS"]).connect()
    calls = SessionCalls()
    calls.attach(bus)
    states = BusStates(config.states)
    states.watch(bus)
    await states.wait()
    recorder = Recorder()
    router = Router(
        config,
        sink=recorder,
        tv=recorder,
        apps=Apps(),
        actions=ActionRunner(sink=recorder, tv=recorder, commands=Commands(), bus=calls),
        clock=Clock(),
        states=states,
    )
    reader = asyncio.StreamReader()
    await asyncio.get_running_loop().connect_read_pipe(
        lambda: asyncio.StreamReaderProtocol(reader), sys.stdin
    )
    print("ready", flush=True)
    while line := (await reader.readline()).decode().strip():
        verb, _, argument = line.partition(" ")
        if verb == "press":
            code = keycodes.code(argument)
            before = len(recorder.events)
            router.handle(InputEvent("cross", keycodes.EV_KEY, code, PRESS))
            router.handle(InputEvent("cross", keycodes.EV_KEY, code, RELEASE))
            await calls.wait()
            print(f"pressed forwarded={len(recorder.events) - before}", flush=True)
        elif verb == "state":
            print(f"state {states.value(argument)}", flush=True)
    await states.close()
    bus.disconnect()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
