"""The remote's `dbus` action and a `when` list on Glance's `State` (contracts.md section 8) against
the real Glance: the example of the remote's README, run by the remote's own code from its build
(support/remote_driver.py), with key presses written to it instead of read from a device."""

from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path

from .test_glance import notification

DRIVER = Path(__file__).resolve().parent / "support" / "remote_driver.py"

# The README's "A button that depends on what is on screen", as written there.
CONFIG = """
[state.glance]
service = "org.bigscreen.Glance"
path = "/org/bigscreen/Glance"
interface = "org.bigscreen.Glance"
property = "State"

[buttons.info]
key = "KEY_INFO"
when = [
    { state = "glance", equals = "passive", tap = { dbus = { service = "org.bigscreen.Glance", path = "/org/bigscreen/Glance", interface = "org.bigscreen.Glance", method = "Execute", args = ['{"id": "{id}", "command": "expand"}'] } } },
    { state = "glance", equals = "fullscreen", tap = { dbus = { service = "org.bigscreen.Glance", path = "/org/bigscreen/Glance", interface = "org.bigscreen.Glance", method = "Execute", args = ['{"id": "{id}", "command": "minimize"}'] } } },
]
"""  # noqa: E501


class Remote:
    def __init__(self, process: asyncio.subprocess.Process) -> None:
        self.process = process

    async def ask(self, line: str) -> str:
        assert self.process.stdin is not None and self.process.stdout is not None
        self.process.stdin.write(line.encode() + b"\n")
        await self.process.stdin.drain()
        return (await asyncio.wait_for(self.process.stdout.readline(), 10)).decode().strip()

    async def state(self, name: str) -> str:
        return (await self.ask(f"state {name}")).removeprefix("state ")


@contextlib.asynccontextmanager
async def remote(tv):
    config = tv.root / "remote.toml"
    config.write_text(CONFIG)
    python = tv.built["bigscreen-remote"].paths["python"]
    process = await asyncio.create_subprocess_exec(
        str(python),
        str(DRIVER),
        str(config),
        env=tv.environment(),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )
    try:
        assert (await asyncio.wait_for(process.stdout.readline(), 30)).strip() == b"ready"
        yield Remote(process)
    finally:
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        await process.wait()


async def until_state(remote_, value: str) -> None:
    for _ in range(100):
        if await remote_.state("glance") == value:
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"the remote never saw Glance {value}")


async def test_the_info_button_expands_and_minimizes_the_real_glance(television):
    tv = await television.start(components=("glance",))
    glance = await tv.target("glance")
    async with remote(tv) as buttons:
        assert await buttons.state("glance") == "idle"
        await tv.ha.command("glance_show", **notification(duration=0, expandable=True))
        await glance.wait_state("passive", timeout=5)
        await until_state(buttons, "passive")
        assert await buttons.ask("press KEY_INFO") == "pressed forwarded=0"
        await glance.wait_state("fullscreen", timeout=5)
        await until_state(buttons, "fullscreen")
        assert await buttons.ask("press KEY_INFO") == "pressed forwarded=0"
        await glance.wait_state("passive", timeout=5)
        await tv.ha.command("glance_dismiss")
        await glance.wait_state("idle", timeout=5)
        await until_state(buttons, "idle")
        # No entry holds: the key does what it did before, it is passed through.
        assert await buttons.ask("press KEY_INFO") == "pressed forwarded=2"
        assert await glance.prop("State") == "idle"


async def test_the_condition_follows_glance_leaving_and_coming_back(television):
    tv = await television.start(components=("glance",))
    async with remote(tv) as buttons:
        assert await buttons.state("glance") == "idle"
        await tv.stop("glance")
        await until_state(buttons, "None")
        assert await buttons.ask("press KEY_INFO") == "pressed forwarded=2"
        await tv.start_component("glance")
        await until_state(buttons, "idle")
