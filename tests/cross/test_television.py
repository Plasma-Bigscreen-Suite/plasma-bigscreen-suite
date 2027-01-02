"""The harness by itself (support/television.py): what needs no build of a component."""

import asyncio
import json
import subprocess

import pytest
from dbus_next import Message, MessageType

from .support.television import BIN, Television


@pytest.fixture
async def tv(dbus_daemon):
    television = Television({})
    await television.start(components=(), bridge=False)
    yield television
    await television.close()


async def test_a_frozen_program_stays_on_the_bus_and_answers_once_thawed(tv):
    await tv.start_fake_glance()
    glance = await tv.target("glance")
    assert (await glance.state())["state"] == "idle"
    tv.freeze("glance")
    asked = asyncio.create_task(glance.state())
    done, _ = await asyncio.wait({asked}, timeout=0.5)
    assert not done and await tv.owned("org.bigscreen.Glance")
    tv.thaw("glance")
    assert (await asyncio.wait_for(asked, 5))["state"] == "idle"


async def test_a_television_that_was_never_started_removes_only_its_own_folder(monkeypatch):
    """A test that skips before it starts one still closes it. The removal is only recorded here."""
    television, removed = Television({}), []
    with monkeypatch.context() as patched:
        patched.setattr("shutil.rmtree", lambda path, **_: removed.append(path))
        await television.close()
    television.root.rmdir()
    assert removed == [television.root]


async def test_only_the_voice_counts_as_spoken(tv):
    assert tv.spoken() == []
    log = tv.root / "television" / "state" / "cross-assist" / "stubs.jsonl"
    log.parent.mkdir(parents=True)
    voice = {"tool": "pw-play", "at": 1.5}
    log.write_text("".join(json.dumps(entry) + "\n" for entry in ({"tool": "pw-record"}, voice)))
    assert tv.spoken() == [voice]


async def test_a_silent_player_answers_nobody_until_it_leaves(tv):
    player = await tv.silent_player()
    read = Message(
        destination="org.mpris.MediaPlayer2.silent",
        path="/org/mpris/MediaPlayer2",
        interface="org.freedesktop.DBus.Properties",
        member="GetAll",
        signature="s",
        body=["org.mpris.MediaPlayer2.Player"],
    )
    asked = asyncio.create_task(tv.kit.call(read))
    done, _ = await asyncio.wait({asked}, timeout=0.5)
    assert not done and len(player.asked) == 1
    player.leave()
    assert (await asyncio.wait_for(asked, 5)).message_type == MessageType.ERROR


async def test_a_launch_lasts_until_the_test_ends_it(tv):
    """The stub `flatpak`: nothing is installed unless the test says so."""

    def flatpak(*argv):
        env = tv.environment(tv.bridge_environment)
        return subprocess.Popen([BIN / "flatpak", *argv], env=env, stdout=subprocess.PIPE, text=True)

    assert flatpak("list").communicate(timeout=5) == ("", None)
    assert flatpak("run", "org.example.App").wait(5) == 0
    (tv.root / "stubs.log").unlink()
    tv.install("org.example.App")
    assert flatpak("list").communicate(timeout=5) == ("org.example.App\n", None) and not tv.launching()
    run = flatpak("run", "org.example.App")
    await asyncio.sleep(0.5)
    assert tv.launching() and run.poll() is None
    tv.end_launch()
    assert run.wait(5) == 1
