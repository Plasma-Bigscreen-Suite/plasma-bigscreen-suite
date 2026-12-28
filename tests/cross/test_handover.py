"""The sound handover across components (contracts.md section 5, "Who owns the sound output"): a film,
and Assist, Glance, Ambient and Couchloom Cast taking the sound from it in every order, with what goes
wrong on the way.

The bridge, Assist, Glance and Ambient are the real programs unless a test says otherwise. Always
stand-ins: Stremio TV (support/stremio.py), Couchloom Cast (`Cast` below), and Assist's microphone,
voice and Home Assistant. A test that needs an older bridge, or one whose `End` fails, uses the kit's
fake bridge. What the bridge was asked comes from a D-Bus monitor (support/calls.py).

All of this is simulated: no sound is made and no device is opened. Whether a television or a receiver
plays anything is only shown by the checklist of docs/testing.md, "On the television and the receiver".

Covered elsewhere and not repeated here: a killed Glance, players the viewer changed meanwhile
(test_interruptions.py, test_scenarios.py), a late reply and an unclear error of a current bridge
(`*.begin_timed_out` in test_kit.py)."""

from __future__ import annotations

import asyncio
import copy
import itertools
import json
import time

import pytest
from dbus_next import Message, MessageType
from dbus_next.errors import DBusError

from bigscreen_contract.fakes.service import own

from .test_glance import notification
from .test_scenarios import DOOR, listed

PLAYER = "app:stremio"
TAKE = {"release_audio": True, "resume": True}
RELEASE, PLAY, PAUSE = ("pause", {"release_audio": True}), ("play", {}), ("pause", {})
TAKE_DEADLINE = 4.5  # seconds a component waits for `Begin`
UNKNOWN_METHOD = "org.freedesktop.DBus.Error.UnknownMethod"
INVALID_ARGS = "org.freedesktop.DBus.Error.InvalidArgs"
HELD = {"hold": True}  # Assist's Home Assistant never answers: the turn lasts until it is cancelled
QUIET = 1.0  # seconds in which nothing more may happen

# How each component is asked to take the sound and to give it back, and the reason it gives.
OWNERS = {
    "assist": (("activate", {"source": "home_assistant"}), ("cancel", {}), "assist_speech"),
    "glance": (
        ("show", notification(duration=0, presentation="fullscreen", pause_media=True)),
        ("dismiss", {"all": True}),
        "glance_fullscreen",
    ),
    "ambient": (("start", {"reason": "cross_test"}), ("stop", {}), "ambient_manual"),
}


class Cast:
    """Couchloom Cast's receiver, as far as the sound goes: its bus name, `Begin` and `End`."""

    def __init__(self, bus) -> None:
        self.bus = bus
        self.held: str | None = None

    async def _call(self, member: str, *body: str):
        reply = await self.bus.call(
            Message(
                destination="org.bigscreen.Bridge",
                path="/org/bigscreen/Bridge",
                interface="org.bigscreen.Bridge.Interruptions",
                member=member,
                signature="s" * len(body),
                body=list(body),
            )
        )
        assert reply.message_type == MessageType.METHOD_RETURN, (reply.error_name, reply.body)
        return reply.body[0] if reply.body else None

    async def start(self) -> None:
        options = json.dumps({"release_audio": True, "resume": False})
        self.held = json.loads(await self._call("Begin", "cast", "sound for a cast", options))[
            "interruption_id"
        ]

    async def stop(self) -> None:
        await self._call("End", self.held, json.dumps({"resume": False}))


class Component:
    """One real component that takes the sound when asked, over its own interface."""

    def __init__(self, target, name: str) -> None:
        self.target = target
        self.begin, self.finish, self.reason = OWNERS[name]

    async def start(self) -> None:
        reply = await self.target.call(self.begin[0], **self.begin[1])
        assert reply.ok, (reply.code, reply.message)

    async def stop(self) -> None:
        reply = await self.target.call(self.finish[0], **self.finish[1])
        assert reply.ok, (reply.code, reply.message)

    async def sound(self) -> str | None:
        return (await self.target.state())["sound"]


async def until(probe, seconds: float, what: str):
    deadline = time.monotonic() + seconds
    while True:
        value = probe()
        if asyncio.iscoroutine(value):
            value = await value
        if value:
            return value
        assert time.monotonic() < deadline, f"timed out waiting for {what}"
        await asyncio.sleep(0.02)


async def require_takeover(tv, components) -> None:
    """Skip with an older release in the set: it does not know this policy (contracts.md section 5)."""
    for name in components:
        state = await (await tv.target(name)).state()
        if "sound_takeover" not in (state.get("features") or []):
            pytest.skip(f"this {name} does not list sound_takeover: an older release")
    if "bridge" in tv.processes:
        # Refused either way, so it starts nothing: a bridge with both options refuses the owner.
        reply = await tv.kit.call(
            Message(
                destination="org.bigscreen.Bridge",
                path="/org/bigscreen/Bridge",
                interface="org.bigscreen.Bridge.Interruptions",
                member="Begin",
                signature="sss",
                body=["nobody", "probe", json.dumps(TAKE)],
            )
        )
        if reply.error_name in (UNKNOWN_METHOD, INVALID_ARGS):
            pytest.skip("this bridge does not know release_audio and resume: an older release")


async def watching(tv, *components, status="Playing"):
    """The television with a film on it: the film, what the bridge is asked, and the components."""
    await tv.start(components=components)
    await require_takeover(tv, components)
    film = await tv.film(status)
    await tv.ha.until(lambda: stremio(tv).get("state") == status.lower(), 15, "the film in the snapshot")
    calls = await tv.bridge_calls()
    return film, calls, {name: Component(await tv.target(name), name) for name in components}


async def with_stand_in(tv, *components, begin_options=("release_audio", "resume")):
    """The same with the kit's fake bridge, which pauses nothing and tells no player to play."""
    await tv.start(components=(), bridge=False)
    bridge = await tv.stand_in_bridge()
    bridge.begin_options = None if begin_options is None else set(begin_options)
    for name in components:
        await tv.start_component(name)
    await require_takeover(tv, components)
    calls = await tv.bridge_calls()
    return bridge, calls, {name: Component(await tv.target(name), name) for name in components}


def stremio(tv) -> dict:
    """The film's application in the bridge's snapshot."""
    return next(app for app in tv.ha.snapshot["apps"] if app["id"] == "stremio")


async def taken(calls, owner: str, count: int = 1):
    """The `count`-th take of an owner, once the bridge has answered it."""

    def answered():
        begun = calls.begun(owner)
        return len(begun) >= count and begun[count - 1].replied is not None

    await until(answered, 8, f"the answer to {owner}")
    return calls.begun(owner)[count - 1]


async def gave_back(calls, owner: str, count: int = 1):
    def ends():
        return [call for call in calls.ended(owner) if call.replied]

    await until(lambda: len(ends()) >= count, 8, f"the End of {owner}")
    return ends()[count - 1]


def assert_one_take(calls, owner: str) -> None:
    """One `Begin` with the options, answered, and one `End` for it."""
    begun, ended = calls.begun(owner), calls.ended(owner)
    assert [(c.member, c.options, c.error) for c in begun] == [("Begin", TAKE, None)], begun
    assert len(ended) == 1 and ended[0].time >= begun[0].replied, ended


async def assert_quiet(film, *, played: int) -> None:
    """The film was started again `played` times in all, and nothing starts it later."""
    await asyncio.sleep(QUIET)
    assert len(film.played) == played, (film.commands, film.calls)
    assert film.status == ("Playing" if played else "Paused")


# --- case 3: "pause this and tell me who stars in it" ------------------------------------------


@pytest.mark.parametrize("paused_by", ["nobody", "the_voice_command", "the_viewer_before"])
async def test_a_film_the_viewer_paused_stays_paused_after_the_answer(television, paused_by):
    """What is playing is known to Home Assistant before the interruption begins and still after it.
    The agent is not here: the test sends the `pause` that it would send during the turn."""
    tv = television
    tv.assist_scenario = {
        "transcript": "pause this and tell me who stars in it",
        "answer": "It stars two actors.",
        "action": False,
    }
    tv.assist_environment = {"STUB_PLAY_SECONDS": "1.5"}
    before = paused_by == "the_viewer_before"
    film, calls, components = await watching(tv, "assist", status="Paused" if before else "Playing")
    ha, assist = tv.ha, components["assist"]

    def now_playing() -> tuple:
        playing = ha.snapshot["now_playing"]
        return playing["app"], playing["title"], playing["position"], stremio(tv)["media"]["content_id"]

    await ha.until(lambda: ha.snapshot["now_playing"], 10, "now_playing")
    context, known = copy.deepcopy(ha.snapshot), now_playing()
    assert calls.calls == [], "the context must be there before anything asks for the sound"
    assert context["interruptions"] == [] and context["now_playing"]["state"] == film.status.lower()
    assert stremio(tv)["audio_open"] is True
    assert known == ("stremio", film.track, 725, "tt0000001")

    assert await ha.command("assist_activate", source="home_assistant") == {}
    begin = await taken(calls, "assist")
    assert begin.arguments[1] == "assist_speech"
    assert json.loads(begin.answer)["players"] == [{"player": PLAYER, "app": "stremio", "released": True}]
    if paused_by == "the_voice_command":
        await ha.command("pause", app="stremio")
        assert not calls.ended("assist"), "the pause must come during the turn"
    await ha.until(lambda: ha.snapshot["interruptions"], 10, "the interruption in the snapshot")
    assert now_playing() == known and ha.snapshot["now_playing"]["state"] == "paused"

    end = await gave_back(calls, "assist")
    await assist.target.wait_state("idle", timeout=15)
    assert (await assist.target.state())["last_outcome"] == "done"
    (voice,) = tv.spoken()
    assert begin.replied <= voice["at"] and voice["at"] + 1.5 <= end.time
    assert not film.held_audio_at(voice["at"]) and not film.held_audio_at(end.time)
    assert_one_take(calls, "assist")
    await assert_quiet(film, played=1 if paused_by == "nobody" else 0)
    said = {"nobody": [RELEASE, PLAY], "the_voice_command": [RELEASE, PAUSE], "the_viewer_before": [RELEASE]}
    assert film.commands == said[paused_by] and film.calls == []
    assert await listed(tv) == [] and await assist.sound() is None


# --- case 4: a takeover over a takeover --------------------------------------------------------


@pytest.mark.parametrize("status", ["Playing", "Paused"])
@pytest.mark.parametrize("kind", ["real", "fake"])
async def test_a_doorbell_over_a_profile_returns_to_it_and_then_to_the_film(television, kind, status):
    """`fake`: the kit's reference Glance, which every other repository develops against."""
    tv = await television.start(components=("glance",) if kind == "real" else ())
    if kind == "fake":
        await tv.start_fake_glance()
        await tv.ha.until(lambda: tv.ha.component("glance"), 15, "the fake Glance in the snapshot")
    await require_takeover(tv, ("glance",))
    ha, glance = tv.ha, await tv.target("glance")
    film, calls = await tv.film(status), await tv.bridge_calls()
    await ha.until(lambda: stremio(tv).get("state") == status.lower(), 15, "the film in the snapshot")
    content = {"type": "sensor", "title": "Profile", "items": [{"label": "Name", "value": "Someone"}]}
    shown = {"presentation": "fullscreen", "duration": 0}
    profile = (await ha.command("glance_show", content=content, priority=50, **shown))["overlay_id"]
    await taken(calls, "glance")
    await until(lambda: active(glance, profile), 5, "the profile")

    content = {"type": "camera", "entity": DOOR, "sources": ha.sources(DOOR)}
    doorbell = (await ha.command("glance_show", content=content, priority=90, **shown))["overlay_id"]
    await until(lambda: active(glance, doorbell), 5, "the doorbell")
    await ha.command("glance_dismiss", overlay_id=doorbell)
    await until(lambda: active(glance, profile), 5, "the profile again")
    await asyncio.sleep(QUIET)
    assert await active(glance, profile) and (await glance.state())["sound"] == "free"
    assert calls.named("End") == [] and film.status == "Paused" and film.played == []
    assert [entry["owner"] for entry in await listed(tv)] == ["glance"]

    await ha.command("glance_dismiss", overlay_id=profile)
    await glance.wait_state("idle", timeout=5)
    await gave_back(calls, "glance")
    assert_one_take(calls, "glance")
    await assert_quiet(film, played=1 if status == "Playing" else 0)
    assert film.commands == ([RELEASE, PLAY] if status == "Playing" else [RELEASE]) and film.calls == []
    assert await listed(tv) == [] and (await glance.state())["sound"] is None


async def active(glance, overlay_id: str) -> bool:
    state = await glance.state()
    return state["state"] == "fullscreen" and (state["active"] or {}).get("overlay_id") == overlay_id


@pytest.mark.parametrize(
    "order", [("assist", "glance", "ambient"), ("ambient", "glance", "assist")], ids="-".join
)
async def test_three_components_over_each_other(television, order):
    """A screensaver someone asked for, a full screen over it and a question over both, closed from
    the top (the first order) or from below: every owner ends once and the film goes on once."""
    tv = television
    tv.assist_scenario = HELD
    film, calls, components = await watching(tv, "ambient", "glance", "assist")
    for name in ("ambient", "glance", "assist"):
        await components[name].start()
        await taken(calls, name)
        assert await components[name].sound() == "free"
    for name in order:
        assert film.played == [] and film.status == "Paused"
        assert len(await listed(tv)) == len(order) - order.index(name)
        await components[name].stop()
        await gave_back(calls, name)
        if name != order[-1]:
            await assert_quiet(film, played=0)
    await assert_quiet(film, played=1)
    for name in order:
        assert_one_take(calls, name)
    assert film.commands == [RELEASE, PLAY] and film.calls == [] and await listed(tv) == []


# --- case 5: overlapping owners ------------------------------------------------------------------


async def takers(tv, names):
    """The owners by name, the Cast stand-in among them, with a film."""
    film, calls, owners = await watching(tv, *(name for name in names if name != "cast"))
    if "cast" in names:
        bus = await tv.connect()
        await own(bus, "org.bigscreen.Cast")
        owners["cast"] = Cast(bus)
    return film, calls, owners


@pytest.mark.parametrize(
    ("order", "first_out"),
    list(itertools.product([("assist", "glance"), ("glance", "cast"), ("cast", "assist")], (0, 1))),
    ids=lambda value: "-then-".join(value) if isinstance(value, tuple) else f"{value}-ends-first",
)
async def test_two_owners_in_either_order(television, order, first_out):
    """The film waits for the last one, and stays paused when Cast was among them (`resume` false)."""
    tv = television
    tv.assist_scenario = HELD
    film, calls, owners = await takers(tv, order)
    for name in order:
        await owners[name].start()
        await taken(calls, name)
    for name in (order[first_out], order[1 - first_out]):
        assert film.status == "Paused" and film.played == []
        await owners[name].stop()
        await gave_back(calls, name)
        if name == order[first_out]:
            await assert_quiet(film, played=0)
    await assert_quiet(film, played=0 if "cast" in order else 1)
    for name in order:
        assert len(calls.begun(name)) == 1 and len(calls.ended(name)) == 1, name
    assert film.commands[0] == RELEASE and PLAY not in film.commands[:-1] and film.calls == []
    assert await listed(tv) == []


@pytest.mark.parametrize("owner", ["assist", "glance", "ambient"])
async def test_cancelled_while_the_film_is_still_letting_go(television, owner):
    tv = television
    tv.assist_scenario = HELD
    film, calls, owners = await watching(tv, owner)
    film.closes_after = 1.5
    await owners[owner].start()
    begin = await until(lambda: calls.begun(owner), 5, "Begin")
    await until(lambda: film.status == "Paused", 5, "the pause")
    asked = time.time()
    await owners[owner].stop()
    assert time.time() - asked < 1 and begin[0].replied is None, "stopped without waiting for the bridge"
    await gave_back(calls, owner)
    assert_one_take(calls, owner)
    await assert_quiet(film, played=1)
    assert film.commands == [RELEASE, PLAY] and tv.spoken() == [] and await listed(tv) == []


# --- case 5: failures --------------------------------------------------------------------------


async def test_speech_that_cannot_be_played_gives_the_sound_back(television):
    """pw-play fails, as when the output cannot be opened (simulated)."""
    tv = television
    tv.assist_environment = {"STUB_PLAY_EXIT": "1"}
    film, calls, components = await watching(tv, "assist")
    await components["assist"].start()
    await gave_back(calls, "assist")
    await components["assist"].target.wait_state("idle", timeout=20)
    assert len(tv.spoken()) == 1
    assert_one_take(calls, "assist")
    await assert_quiet(film, played=1)
    assert film.commands == [RELEASE, PLAY] and film.calls == [] and await listed(tv) == []


async def test_a_film_that_does_not_let_go_delays_the_answer_but_does_not_stop_it(television):
    tv = television
    tv.assist_environment = {"STUB_PLAY_SECONDS": "1.5"}
    film, calls, components = await watching(tv, "assist")
    film.closes_after = None
    await components["assist"].start()
    begin = await taken(calls, "assist")
    assert json.loads(begin.answer)["players"][0]["released"] is False
    assert begin.replied - begin.time < TAKE_DEADLINE
    assert await components["assist"].sound() == "busy"
    await gave_back(calls, "assist")
    (voice,) = tv.spoken()
    assert voice["at"] >= begin.replied and film.held_audio_at(voice["at"])
    assert_one_take(calls, "assist")
    await assert_quiet(film, played=1)
    assert film.commands == [RELEASE, PLAY]


@pytest.mark.parametrize("crash", [False, True], ids=["restarted", "crashed"])
async def test_a_bridge_that_restarts_starts_nothing_and_is_asked_nothing_old(television, crash):
    tv = television
    tv.assist_scenario = HELD
    film, calls, components = await watching(tv, "assist", "glance")
    for name, component in components.items():
        await component.start()
        await taken(calls, name)
    await tv.restart_bridge(crash=crash)
    await tv.ha.until(lambda: stremio(tv).get("state") == "paused", 15, "the film at the new bridge")
    for component in components.values():
        await until(lambda component=component: no_sound(component), 5, "sound to be null")
        await component.stop()
    await assert_quiet(film, played=0)
    assert calls.named("End") == [] and await listed(tv) == []
    # The new bridge is used as usual, and what it did not pause it does not play.
    await components["assist"].start()
    await taken(calls, "assist", 2)
    await components["assist"].stop()
    await gave_back(calls, "assist")
    await assert_quiet(film, played=0)
    assert [call.id for call in calls.named("End")] == [calls.begun("assist")[1].id]


async def no_sound(component) -> bool:
    return await component.sound() is None


async def test_an_owner_that_crashes_leaves_the_film_to_the_one_that_is_left(television):
    tv = television
    tv.assist_scenario = HELD
    film, calls, components = await watching(tv, "glance", "assist")
    for name in ("glance", "assist"):
        await components[name].start()
        await taken(calls, name)
    await tv.kill("assist")
    await until(lambda: only(tv, "glance"), 10, "the crashed owner's interruption to end")
    await assert_quiet(film, played=0)
    # What Assist wrote down before it died must not start the film either.
    await tv.start_component("assist")
    await assert_quiet(film, played=0)
    await components["glance"].stop()
    await gave_back(calls, "glance")
    await assert_quiet(film, played=1)
    assert_one_take(calls, "glance")
    assert calls.ended("assist") == [] and film.commands == [RELEASE, PLAY] and film.calls == []


async def only(tv, *owners) -> bool:
    return [entry["owner"] for entry in await listed(tv)] == list(owners)


async def test_a_cast_that_crashes_leaves_the_film_paused(television):
    tv = television
    film, _, owners = await takers(tv, ("cast", "glance"))
    await owners["cast"].start()
    await owners["glance"].start()
    await until(lambda: only(tv, "cast", "glance"), 5, "both interruptions")
    owners["cast"].bus.disconnect()
    await until(lambda: only(tv, "glance"), 10, "the crashed cast's interruption to end")
    await owners["glance"].stop()
    await until(lambda: only(tv), 5, "the last interruption to end")
    await assert_quiet(film, played=0)
    assert film.commands == [RELEASE]


@pytest.mark.parametrize("owner", ["assist", "glance", "ambient"])
async def test_a_release_that_fails_is_not_repeated(television, owner):
    """`End` fails and the interruption stays listed (the kit's fake bridge): the next session has its
    own, and the old id is never ended again."""
    tv = television
    tv.assist_scenario = HELD
    bridge, calls, owners = await with_stand_in(tv, owner)

    async def fail(call):
        raise DBusError("org.freedesktop.DBus.Error.Failed", "the test says so")

    bridge.on_end = fail
    for count in (1, 2):
        await owners[owner].start()
        await taken(calls, owner, count)
        await owners[owner].stop()
        await gave_back(calls, owner, count)
        await owners[owner].target.wait_state("idle", timeout=10)
    await asyncio.sleep(QUIET)
    begun, ended = calls.begun(owner), calls.ended(owner)
    assert [call.id for call in ended] == [call.id for call in begun] and len(set(bridge.interruptions)) == 2
    assert all(call.error == "org.freedesktop.DBus.Error.Failed" for call in ended)
    assert await owners[owner].sound() is None


@pytest.mark.parametrize("while_active", [True, False], ids=["while_active", "after_it_ended"])
@pytest.mark.parametrize("owner", ["assist", "glance", "ambient"])
async def test_a_bridge_that_hangs_answers_late(television, owner, while_active):
    """The real bridge is stopped (SIGSTOP) past the owner's deadline and goes on afterwards.

    Assist does not wait for it to pause the film: it does that itself over MPRIS, and undoes only its own
    pause. When the turn is over before the bridge goes on, the bridge still carries out the old `Begin`, so
    the film stops once more until the `End` that follows at once."""
    tv = television
    tv.assist_scenario = HELD
    film, calls, owners = await watching(tv, owner)
    tv.freeze("bridge")
    await owners[owner].start()
    begin = (await until(lambda: calls.begun(owner), 5, "Begin"))[0]
    await asyncio.sleep(TAKE_DEADLINE + 1)
    assert begin.replied is None and await owners[owner].sound() is None
    assert calls.named("List") == [], "nothing is reconciled while what asked is active"
    if while_active:
        tv.thaw("bridge")
        await until(lambda: begin.replied, 10, "the late reply")
        await until(lambda: holds(owners[owner]), 5, "the late reply to be adopted")
        await assert_quiet(film, played=0)
        assert calls.named("End") == []
        await owners[owner].stop()
    else:
        await owners[owner].stop()
        await until(lambda: calls.named("List"), 5, "List once it ended")
        tv.thaw("bridge")
    await gave_back(calls, owner)
    await asyncio.sleep(QUIET)
    assert_one_take(calls, owner)
    # Each Play undoes one Pause of the same program, and the film ends as the viewer had it.
    own_pause = owner == "assist"
    assert film.calls == (["Pause", "Play"] if own_pause else [])
    assert film.commands == ([RELEASE] if own_pause and while_active else [RELEASE, PLAY])
    assert film.status == "Playing" and len(film.played) == (2 if own_pause and not while_active else 1)
    assert await listed(tv) == [] and await owners[owner].sound() is None


async def holds(component) -> bool:
    return await component.sound() == "free"


# --- case 5: older bridges (the kit's fake bridge) ---------------------------------------------


@pytest.mark.parametrize("owner", ["assist", "glance", "ambient"])
@pytest.mark.parametrize("version", ["0.13", "0.14"])
async def test_an_older_bridge_is_asked_again_only_as_it_can_answer(television, version, owner):
    """0.13 has no options, 0.14 has them without `resume`. A plain player stands in for the film: the
    fake bridge pauses nothing, so Assist pauses it itself, as before there was a bridge to ask."""
    tv = television
    tv.assist_scenario = HELD
    known = None if version == "0.13" else ("release_audio",)
    _, calls, owners = await with_stand_in(tv, owner, begin_options=known)
    playing, paused = await tv.player("crossplaying"), await tv.player("crosspaused", status="Paused")
    await owners[owner].start()
    await taken(calls, owner, 2)
    await until(lambda: held_sound(owners[owner]), 5, "sound in get_state")
    assert await owners[owner].sound() == ("unknown" if version == "0.13" else "free")
    if owner == "assist":
        await until(lambda: playing.status == "Paused", 5, "Assist's own pause")
    await owners[owner].stop()
    await gave_back(calls, owner)
    await asyncio.sleep(QUIET)
    second = (None, None) if version == "0.13" else ({"release_audio": True}, None)
    first = (TAKE, UNKNOWN_METHOD if version == "0.13" else INVALID_ARGS)
    assert [(call.options, call.error) for call in calls.begun(owner)] == [first, second]
    assert len(calls.named("End")) == 1 and calls.named("End")[0].options is None
    assert playing.calls == (["Pause", "Play"] if owner == "assist" else [])
    assert paused.calls == [] and playing.status == "Playing"


async def held_sound(component) -> bool:
    return await component.sound() is not None


@pytest.mark.parametrize("owner", ["assist", "glance", "ambient"])
async def test_an_older_bridge_that_gives_no_clear_answer_is_not_asked_a_third_time(television, owner):
    """The plain `Begin` of a 0.13 bridge starts an interruption and never says so: `List` finds it
    once what asked has ended, and it is ended once."""
    tv = television
    tv.assist_scenario = HELD
    bridge, calls, owners = await with_stand_in(tv, owner, begin_options=None)
    never = asyncio.Event()

    async def silent(call):
        await never.wait()

    bridge.on_reply = silent
    await owners[owner].start()
    await until(lambda: len(calls.begun(owner)) == 2, 5, "the plain Begin")
    await asyncio.sleep(1.5 + 1)  # the deadline of the plain form, and a moment
    assert len(calls.begun(owner)) == 2 and calls.named("List") == [] and calls.named("End") == []
    (lost,) = bridge.interruptions
    await owners[owner].stop()
    await until(lambda: calls.named("End"), 8, "the End of what List showed")
    never.set()
    await asyncio.sleep(QUIET)
    assert [call.id for call in calls.named("End")] == [lost] and bridge.interruptions == {}
    assert len(calls.begun(owner)) == 2 and calls.named("List")
