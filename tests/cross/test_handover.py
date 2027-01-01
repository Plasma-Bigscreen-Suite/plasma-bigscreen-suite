"""The sound handover across components (contracts.md section 5, "Who owns the sound output"): a film,
and Assist, Glance, Ambient and Couchloom Cast taking the sound from it in every order, with what goes
wrong on the way.

The bridge, Assist, Glance and Ambient are the real programs unless a test says otherwise. Always
stand-ins: Stremio TV (support/stremio.py), Couchloom Cast (`Cast` below), and Assist's microphone,
voice and Home Assistant. A test that needs an older bridge, or one whose `End` fails, uses the kit's
fake bridge. What the bridge was asked comes from a D-Bus monitor (support/calls.py), and what the film
was told from the film: every command that reached its control hook or its MPRIS player, in order.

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
import re
import time

import pytest
from dbus_next import Message, MessageType
from dbus_next.errors import DBusError

from bigscreen_contract.fakes.service import own
from bigscreen_contract.launch import name_owner

from .support.ha import BridgeRefused
from .support.television import REPOSITORY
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
# The last releases without the policy (contracts.md section 5): only with these may a test be skipped.
LAST_WITHOUT = {
    "bigscreen-bridge": (0, 14, 0),
    "plasma-glance": (0, 6, 4),
    "plasma-ambient": (0, 7, 5),
    "plasma-assist": (0, 9, 7),
}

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


# The last released bridge that undoes any pause it finds, and that has no limit on interruptions.
LAST_UNSURE = (0, 15, 1)


def is_release_up_to(tv, repository: str, last: tuple[int, int, int]) -> bool:
    release = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", tv.built[repository].ref)
    return bool(release) and tuple(map(int, release.groups())) <= last


def lacks_takeover(tv, repository: str, what: str) -> None:
    """Skip with an older release in the set; a branch or a newer release must know the policy."""
    ref = tv.built[repository].ref
    if is_release_up_to(tv, repository, LAST_WITHOUT[repository]):
        pytest.skip(f"{repository} {ref} {what}: an older release")
    pytest.fail(f"{repository} {ref} {what}")


async def require_takeover(tv, components) -> None:
    for name in components:
        state = await (await tv.target(name)).state()
        if "sound_takeover" not in (state.get("features") or []):
            lacks_takeover(tv, REPOSITORY[name], "does not list sound_takeover")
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
            lacks_takeover(tv, "bigscreen-bridge", "does not know release_audio and resume")


def require_newer_bridge(tv, older: str) -> None:
    """For what section 5 says of "the next release of the bridge"; `older` is what this one does."""
    if is_release_up_to(tv, "bigscreen-bridge", LAST_UNSURE):
        pytest.skip(f"bigscreen-bridge {tv.built['bigscreen-bridge'].ref} {older}: an older release")


def require_viewers_pause(tv) -> None:
    """Section 5, "Whose pause it was"."""
    require_newer_bridge(tv, "undoes any pause")


async def watching_a_bridge_that_hangs(tv, owner):
    """`watching`, and the bridge is stopped."""
    require_viewers_pause(tv)
    film, calls, owners = await watching(tv, owner)
    tv.freeze("bridge")
    return film, calls, owners[owner]


async def watching(tv, *components, status="Playing", control=True, trails=0.0):
    """The television with a film the bridge knows (`tv.film`): the film, what the bridge is asked, and
    the components."""
    await tv.start(components=components)
    await require_takeover(tv, components)
    film = await tv.film(status, control=control, trails=trails)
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


def assert_one_take(calls, owner: str, *, before_the_answer: bool = False) -> None:
    """One `Begin` with the options, answered, and one `End` for it: after the answer, unless `List` may
    have shown the id before (section 5: the owner then ends it at once)."""
    begun, ended = calls.begun(owner), calls.ended(owner)
    assert [(c.member, c.options, c.error) for c in begun] == [("Begin", TAKE, None)], begun
    earliest = begun[0].time if before_the_answer else begun[0].replied
    assert len(ended) == 1 and ended[0].time >= earliest, ended


async def assert_told(film, *commands, mpris=()) -> None:
    """In all, the film was told exactly this through its control hook and through MPRIS, nothing follows,
    and it plays only if one of these was a play."""
    await asyncio.sleep(QUIET)
    assert (film.commands, film.calls) == (list(commands), list(mpris)), film.asked
    plays = commands.count(PLAY) + mpris.count("Play")
    assert len(film.played) == plays
    assert film.status == ("Playing" if plays else "Paused")


async def told_by(tv, film, since: float = 0.0) -> list[tuple[float, str, str]]:
    """Every command the film got: seconds after `since`, who sent it (`bridge`, a component, or the unique
    name) and what."""
    names = {await name_owner(tv.kit, "org.bigscreen.Bridge"): "bridge"}
    for name in OWNERS:
        names[await name_owner(tv.kit, f"org.bigscreen.{name.capitalize()}")] = name
    return [(round(at - since, 3), names.get(sender, sender), what) for at, sender, what in film.asked]


async def senders(tv, film) -> dict[str, set[str]]:
    sent: dict[str, set[str]] = {}
    for _, sender, what in await told_by(tv, film):
        sent.setdefault(sender, set()).add(what)
    return sent


async def assert_no_play(tv, film, since: float) -> list[tuple[float, str, str]]:
    """No play of any kind reached the film, and it is paused. What it was told."""
    await asyncio.sleep(QUIET)
    told = await told_by(tv, film, since)
    plays = [entry for entry in told if entry[2] not in ("hook pause", "mpris Pause")]
    assert plays == [], f"{told}, in seconds from Begin"
    assert (film.played, film.status) == ([], "Paused")
    return told


async def assert_never_played(tv, film, since: float) -> None:
    """The same for a film whose pause the bridge can see: it sends only the one pause that closes the
    sound output."""
    told = await assert_no_play(tv, film, since)
    assert [entry[1:] for entry in told] == [("bridge", "hook pause")], told
    assert film.commands == [RELEASE]


async def failed_answers(tv) -> list[str]:
    """What Assist's signal `Playback` says from now on: "failed" when the voice was not heard."""
    bus, statuses = await tv.connect(), []

    def heard(message) -> None:
        if message.message_type == MessageType.SIGNAL and message.member == "Playback":
            statuses.append(message.body[0])

    bus.add_message_handler(heard)
    reply = await bus.call(
        Message(
            destination="org.freedesktop.DBus",
            path="/org/freedesktop/DBus",
            interface="org.freedesktop.DBus",
            member="AddMatch",
            signature="s",
            body=["type='signal',interface='org.bigscreen.Assist',member='Playback'"],
        )
    )
    assert reply.message_type == MessageType.METHOD_RETURN, reply.body
    return statuses


# --- how the film is reached -------------------------------------------------------------------


async def test_a_film_without_its_control_hook_is_paused_and_played_over_mpris(television):
    """The bridge can act on the film's MPRIS player, and does while the application offers nothing
    better. So where the other tests see nothing come through MPRIS, that was the bridge's choice."""
    tv = television
    film, calls, components = await watching(tv, "glance", control=False)
    await components["glance"].start()
    begin = await taken(calls, "glance")
    player = {"player": f"mpris:{film.bus.unique_name}", "app": "stremio", "released": None}
    assert json.loads(begin.answer)["players"] == [player]
    await assert_told(film, mpris=["Pause"])
    await components["glance"].stop()
    await gave_back(calls, "glance")
    await assert_told(film, mpris=["Pause", "Play"])
    assert await senders(tv, film) == {"bridge": {"mpris Pause", "mpris Play"}}


# --- case 3: "pause this and tell me who stars in it" ------------------------------------------


@pytest.mark.parametrize("paused_by", ["nobody", "the_voice_command", "the_viewer_before"])
async def test_a_film_the_viewer_paused_stays_paused_after_the_answer(television, paused_by):
    """What is playing is known to Home Assistant before the interruption begins and still during it.

    `the_voice_command`: the film stays paused when a `pause` reaches the bridge during the turn. The test
    itself sends that `pause`. Nothing here shows that the agent's pause tool sends one: by then the
    bridge has paused the film already, and a tool that acts only on a playing film sends nothing. That
    tool belongs to the Home Assistant integration and is proven in its repository."""
    tv = television
    require_newer_bridge(tv, "has no interruptions in its snapshot")
    tv.assist_scenario = {
        "transcript": "pause this and tell me who stars in it",
        "answer": "It stars two actors.",
        "action": False,
    }
    tv.assist_environment = {"STUB_PLAY_SECONDS": "1.5"}
    before = paused_by == "the_viewer_before"
    film, calls, components = await watching(tv, "assist", status="Paused" if before else "Playing")
    ha, assist, failed = tv.ha, components["assist"], await failed_answers(tv)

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
    assert (film.commands, film.calls) == ([RELEASE], []), "one pause at Begin"
    if paused_by == "the_voice_command":
        await ha.command("pause", app="stremio")
        assert not calls.ended("assist"), "the pause must come during the turn"
    await ha.until(lambda: ha.snapshot["interruptions"], 10, "the interruption in the snapshot")
    assert now_playing() == known and ha.snapshot["now_playing"]["state"] == "paused"

    end = await gave_back(calls, "assist")
    await assist.target.wait_state("idle", timeout=15)
    assert (await assist.target.state())["last_outcome"] == "done"
    (voice,) = tv.spoken()
    assert failed == [] and begin.replied <= voice["at"] and voice["at"] + 1.5 <= end.time
    assert not film.held_audio_at(voice["at"]) and not film.held_audio_at(end.time)
    assert_one_take(calls, "assist")
    after = {"nobody": [PLAY], "the_voice_command": [PAUSE], "the_viewer_before": []}[paused_by]
    await assert_told(film, RELEASE, *after)
    assert all(at >= end.time for at in film.played)
    assert await listed(tv) == [] and await assist.sound() is None


# --- case 4: a takeover over a takeover --------------------------------------------------------


@pytest.mark.parametrize("status", ["Playing", "Paused"])
@pytest.mark.parametrize("kind", ["real", "fake"])
@pytest.mark.parametrize("opened_by", ["automation", "person"])
async def test_a_doorbell_over_a_profile_returns_to_it_and_then_to_the_film(
    television, opened_by, kind, status
):
    """`fake`: the kit's reference Glance, which every other repository develops against. `person`: the
    profile was opened on the television itself, not by Home Assistant (section 2, "Queueing")."""
    tv = await television.start(components=("glance",) if kind == "real" else ())
    if kind == "fake":
        await tv.start_fake_glance()
        await tv.ha.until(lambda: tv.ha.component("glance"), 15, "the fake Glance in the snapshot")
    await require_takeover(tv, ("glance",))
    ha, glance = tv.ha, await tv.target("glance")
    film, calls = await tv.film(status), await tv.bridge_calls()
    content = {"type": "sensor", "title": "Profile", "items": [{"label": "Name", "value": "Someone"}]}
    shown = {"presentation": "fullscreen", "duration": 0}
    if opened_by == "person":
        reply = await glance.call("show", content=content, priority=50, **shown)
        assert reply.ok, (reply.code, reply.message)
        profile = reply.result["overlay_id"]
        await until(lambda: active(glance, profile), 5, "the profile")
        # It is a person's: what is not fullscreen has to wait.
        waiting = (await ha.command("glance_show", **notification(duration=0), priority=80))["overlay_id"]
        assert await active(glance, profile) and (await glance.state())["queued"] == 1
        await ha.command("glance_dismiss", overlay_id=waiting)
    else:
        profile = (await ha.command("glance_show", content=content, priority=50, **shown))["overlay_id"]
    await taken(calls, "glance")
    await until(lambda: active(glance, profile), 5, "the profile")

    content = {"type": "camera", "entity": DOOR, "sources": ha.sources(DOOR)}
    doorbell = (await ha.command("glance_show", content=content, priority=90, **shown))["overlay_id"]
    await until(lambda: active(glance, doorbell), 5, "the doorbell")
    await ha.command("glance_dismiss", overlay_id=doorbell)
    await until(lambda: active(glance, profile), 5, "the profile again")
    await assert_told(film, RELEASE)
    assert await active(glance, profile) and (await glance.state())["sound"] == "free"
    assert calls.named("End") == []
    assert [entry["owner"] for entry in await listed(tv)] == ["glance"]

    await ha.command("glance_dismiss", overlay_id=profile)
    await glance.wait_state("idle", timeout=5)
    await gave_back(calls, "glance")
    assert_one_take(calls, "glance")
    await assert_told(film, RELEASE, *([PLAY] if status == "Playing" else []))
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
        await assert_told(film, RELEASE)
        assert len(await listed(tv)) == len(order) - order.index(name)
        await components[name].stop()
        await gave_back(calls, name)
    await assert_told(film, RELEASE, PLAY)
    for name in order:
        assert_one_take(calls, name)
    assert await listed(tv) == []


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
        await assert_told(film, RELEASE)
        await owners[name].stop()
        await gave_back(calls, name)
    await assert_told(film, RELEASE, *([] if "cast" in order else [PLAY]))
    for name in order:
        assert len(calls.begun(name)) == 1 and len(calls.ended(name)) == 1, name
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
    await assert_told(film, RELEASE, PLAY)
    assert await listed(tv) == []


# --- case 5: failures --------------------------------------------------------------------------


async def test_speech_that_cannot_be_played_gives_the_sound_back(television):
    """pw-play fails, as when the output cannot be opened (simulated), and Assist says so itself."""
    tv = television
    tv.assist_environment = {"STUB_PLAY_EXIT": "1"}
    film, calls, components = await watching(tv, "assist")
    failed = await failed_answers(tv)
    await components["assist"].start()
    await taken(calls, "assist")
    assert (film.commands, film.calls) == ([RELEASE], [])
    await until(lambda: failed, 15, "Assist to say that the answer was not heard")
    end = await gave_back(calls, "assist")
    await components["assist"].target.wait_state("idle", timeout=20)
    (voice,) = tv.spoken()
    assert failed == ["failed"] and end.time >= voice["at"]
    assert "the spoken answer could not be played" in tv.logs()
    assert_one_take(calls, "assist")
    await assert_told(film, RELEASE, PLAY)
    assert await listed(tv) == [] and await components["assist"].sound() is None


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
    await assert_told(film, RELEASE, PLAY)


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
    await assert_told(film, RELEASE)
    assert calls.named("End") == [] and await listed(tv) == []
    # The new bridge is used as usual, and what it did not pause it does not play.
    await components["assist"].start()
    await taken(calls, "assist", 2)
    await components["assist"].stop()
    await gave_back(calls, "assist")
    await assert_told(film, RELEASE)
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
    await assert_told(film, RELEASE)
    # Nor does a new Assist start it. (It writes down only players it paused itself; the bridge did here.)
    await tv.start_component("assist")
    await assert_told(film, RELEASE)
    await components["glance"].stop()
    await gave_back(calls, "glance")
    await assert_told(film, RELEASE, PLAY)
    assert_one_take(calls, "glance")
    assert calls.ended("assist") == []


async def test_an_ambient_that_crashes_gives_the_film_back(television):
    tv = television
    film, calls, components = await watching(tv, "ambient")
    await components["ambient"].start()
    await taken(calls, "ambient")
    await assert_told(film, RELEASE)
    await tv.kill("ambient")
    await until(lambda: only(tv), 10, "the crashed owner's interruption to end")
    await assert_told(film, RELEASE, PLAY)
    assert calls.named("End") == []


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
    await assert_told(film, RELEASE)


@pytest.mark.parametrize("owner", ["assist", "glance", "ambient"])
async def test_a_release_that_fails_is_not_repeated(television, owner):
    """`End` fails (the kit's fake bridge): it is not tried again by itself, and the next session begins and
    ends its own interruption. What a later `List` that still shows the old one leads to is not covered
    here, since nothing asks for `List`."""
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


@pytest.mark.parametrize("owner", ["assist", "glance", "ambient"])
async def test_a_busy_bridge_is_not_asked_again(television, owner):
    """The real bridge is full: 64 guards, which pause nothing. After `Busy` there is no second `Begin` in
    any form, and nothing to end or to look for. The film goes on, except under Assist, which without an
    interruption pauses it itself over MPRIS for as long as the turn lasts."""
    tv = television
    require_newer_bridge(tv, "has no limit")
    tv.assist_scenario = HELD
    film, calls, owners = await watching(tv, owner)
    bus = await tv.connect()
    await own(bus, "org.bigscreen.Cast")
    cast = Cast(bus)
    for _ in range(64):
        await cast._call("Guard", "cast", "the test fills the bridge")
    await owners[owner].start()
    refused = await taken(calls, owner)
    assert (refused.options, refused.error) == (TAKE, "org.bigscreen.Bridge.Error.Busy")
    await asyncio.sleep(QUIET)
    assert await owners[owner].sound() is None
    assert film.calls == (["Pause"] if owner == "assist" else [])
    await owners[owner].stop()
    await owners[owner].target.wait_state("idle", timeout=10)
    await asyncio.sleep(QUIET)
    assert calls.begun(owner) == [refused] and film.commands == []
    assert film.calls == (["Pause", "Play"] if owner == "assist" else []) and film.status == "Playing"
    assert calls.named("End") == [] and calls.named("List") == []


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
        await assert_told(film, RELEASE, mpris=["Pause"] if owner == "assist" else [])
        assert calls.named("End") == []
        await owners[owner].stop()
    else:
        await owners[owner].stop()
        await until(lambda: calls.named("List"), 5, "List once it ended")
        tv.thaw("bridge")
    await gave_back(calls, owner)
    # Each Play undoes one Pause of the same program, and the film ends as the viewer had it.
    own_pause = owner == "assist"
    told = [RELEASE] if own_pause and while_active else [RELEASE, PLAY]
    await assert_told(film, *told, mpris=["Pause", "Play"] if own_pause else [])
    assert_one_take(calls, owner, before_the_answer=not while_active)
    sent = {"bridge": {"hook " + command for command, _ in told}}
    if own_pause:
        sent["assist"] = {"mpris Pause", "mpris Play"}
    assert await senders(tv, film) == sent
    assert await listed(tv) == [] and await owners[owner].sound() is None


@pytest.mark.parametrize("paused", ["before_begin", "after_begin"])
@pytest.mark.parametrize("owner", ["assist", "glance", "ambient"])
async def test_a_film_the_viewer_pauses_while_the_bridge_hangs_stays_paused(television, owner, paused):
    """The viewer pauses with the remote while the bridge is stopped: just before the `Begin` that stays
    unanswered, or after it. Nobody but the viewer paused the film, so no `End` may play it."""
    tv = television
    tv.assist_scenario = HELD
    film, calls, component = await watching_a_bridge_that_hangs(tv, owner)
    if paused == "before_begin":
        film.set_status("Paused")
    await component.start()
    (begin,) = await until(lambda: calls.begun(owner), 5, "Begin")
    if paused == "after_begin":
        film.set_status("Paused")
    await asyncio.sleep(QUIET)
    assert begin.replied is None and film.asked == [], "the viewer's own pause, and nobody else's"
    tv.thaw("bridge")
    await taken(calls, owner)
    await until(lambda: holds(component), 5, "the answer to be adopted")
    await component.stop()
    await gave_back(calls, owner)
    assert_one_take(calls, owner)
    await assert_never_played(tv, film, begin.time)
    assert await listed(tv) == []


@pytest.mark.parametrize("owner", ["glance", "ambient"])
async def test_a_film_that_pauses_itself_before_a_late_answer_stays_paused(television, owner):
    """The owner's deadline passes, so it shows its surface without an answer, and the film loses the
    focus and pauses itself (there is no compositor here: the test pauses it at that time). The bridge
    learns of that pause only with the `Begin`, cannot tell it from the viewer's, and leaves the film
    paused (section 5). Assist is not here: without an answer it pauses the film itself."""
    tv = television
    film, calls, component = await watching_a_bridge_that_hangs(tv, owner)
    await component.start()
    (begin,) = await until(lambda: calls.begun(owner), 5, "Begin")
    await asyncio.sleep(TAKE_DEADLINE + 0.5)
    assert begin.replied is None and film.asked == []
    film.set_status("Paused")
    tv.thaw("bridge")
    await until(lambda: holds(component), 10, "the late reply to be adopted")
    await component.stop()
    await gave_back(calls, owner)
    assert_one_take(calls, owner)
    await assert_never_played(tv, film, begin.time)


# The viewer pauses inside a request: after the bridge has asked the film for its state, before it answers
# the caller. What Glance shows for each call, and for how long the bridge is stopped: past its own deadline
# (1 and 3 seconds), within Glance's (1.5 and 4.5).
CARDS = {"Guard": ("interactive", 1.2), "Begin": ("fullscreen", 3.3)}
DEADLINES = {"Guard": 1.0, "Begin": 3.0}  # seconds the bridge takes at most to answer them


async def showing(tv, member: str, *, control: bool = True, trails: float = 0.0):
    """The film, what the bridge is asked, and a Glance whose card makes this call."""
    require_viewers_pause(tv)
    film, calls, components = await watching(tv, "glance", control=control, trails=trails)
    glance = components["glance"]
    glance.begin = ("show", notification(duration=0, presentation=CARDS[member][0]))
    return film, calls, glance


async def closed_again(calls, glance, member: str) -> float:
    """Glance's card is closed and its interruption ended; when that had begun."""
    (call,) = calls.begun("glance")
    assert (call.member, call.error) == (member, None)
    await glance.stop()
    await gave_back(calls, "glance")
    return call.time


@pytest.mark.parametrize("read", [1, 2], ids=["first_read", "second_read"])
@pytest.mark.parametrize("control", [True, False], ids=["hook", "mpris"])
@pytest.mark.parametrize("member", CARDS)
async def test_the_viewer_pauses_while_the_bridge_is_stopped_inside_a_request(
    television, member, control, read
):
    """The bridge asks the film, which says that it plays, and is stopped before it can read that. When it
    goes on, its deadline is over and all it knows is out of date. A request asks more than once: at the
    start, and again before the bridge pauses the film or answers (counted from when the test knows of the
    request). The control hook takes a moment over what it is asked next, so that the bridge has to judge by
    what it had; the MPRIS player answers at once."""
    tv = television
    film, calls, glance = await showing(tv, member, control=control)
    stopped = asyncio.Event()
    reads = 0

    def stop() -> None:
        nonlocal reads
        reads += bool(calls.begun("glance"))
        if reads == read and not stopped.is_set():
            tv.freeze("bridge")
            stopped.set()

    film.on_read = stop
    await glance.start()
    await asyncio.wait_for(stopped.wait(), 5)
    await asyncio.sleep(0.2)
    (call,) = calls.begun("glance")
    assert call.replied is None and film.asked == [] and film.status == "Playing"
    film.set_status("Paused")
    await asyncio.sleep(CARDS[member][1] - 0.2)
    assert call.replied is None and film.asked == []
    film.held = asyncio.Event()
    tv.thaw("bridge")
    await asyncio.sleep(0.2)
    film.held.set()
    await taken(calls, "glance")
    await assert_no_play(tv, film, await closed_again(calls, glance, member))
    assert await listed(tv) == []


@pytest.mark.parametrize("control", [True, False], ids=["hook", "mpris"])
@pytest.mark.parametrize("member", CARDS)
async def test_the_viewer_pauses_while_another_player_keeps_the_bridge_waiting(television, member, control):
    """The film has said that it plays; the bridge waits up to 5 seconds for a player that hangs, and answers
    Glance before that. The viewer pauses just before the answer, after the last time that the film said so:
    its control hook takes a moment to answer what it is asked in between, and over MPRIS the bridge asked
    only once, at the start."""
    tv = television
    film, calls, glance = await showing(tv, member, control=control)
    silent = await tv.silent_player()
    # The bridge reads the new player on its own first. After that it is quiet until its next full pass.
    await until(lambda: silent.asked and time.time() - silent.asked[-1] > 5.3, 30, "the bridge to give up")
    await glance.start()
    (call,) = await until(lambda: calls.begun("glance"), 5, "the call")
    answer = call.time + DEADLINES[member]
    await asyncio.sleep(answer - 0.4 - time.time())
    film.held = asyncio.Event()
    await asyncio.sleep(answer - 0.07 - time.time())
    film.held.set()
    film.set_status("Paused")
    assert call.replied is None and film.asked == [], "the pause must come before the answer"
    await taken(calls, "glance")
    silent.leave()
    await assert_no_play(tv, film, await closed_again(calls, glance, member))
    assert await listed(tv) == []


# The film's control hook trails what it does; its MPRIS player announces it at once (`FakeStremio.trails`).
TRAILS = 1.0


@pytest.mark.parametrize("member", CARDS)
async def test_the_viewer_pauses_just_before_the_overlay_and_the_hook_does_not_show_it_yet(
    television, member
):
    tv = television
    film, calls, glance = await showing(tv, member, trails=TRAILS)
    paused = time.time()
    film.set_status("Paused")
    await glance.start()
    (call,) = await until(lambda: calls.begun("glance"), 5, "the call")
    await taken(calls, "glance")
    await asyncio.sleep(TRAILS + 0.3)
    # What the bridge decides by: the reading before its own pause, or for a `Guard` the one after its answer.
    if member == "Begin":
        decided = [state for at, state in film.said if paused <= at <= film.asked[0][0]][-1:]
    else:
        decided = [state for at, state in film.said if at >= call.replied][:1]
    assert decided == ["playing"], f"the hook must still say that it plays: {film.said}, from {paused}"
    await assert_no_play(tv, film, await closed_again(calls, glance, member))
    assert await listed(tv) == []


async def test_the_viewer_plays_and_pauses_again_after_the_bridges_pause_and_the_hook_never_shows_it(
    television,
):
    tv = television
    film, calls, glance = await showing(tv, "Begin", trails=TRAILS)
    await glance.start()
    await taken(calls, "glance")
    await asyncio.sleep(TRAILS + 0.3)
    assert [what for _, _, what in film.asked] == ["hook pause"] and film.played == []
    film.set_status("Playing")
    await asyncio.sleep(0.3)
    film.set_status("Paused")
    (played,) = film.played
    film.played.clear()  # that was the viewer
    await asyncio.sleep(TRAILS + 0.3)
    await assert_no_play(tv, film, await closed_again(calls, glance, "Begin"))
    said = {state for at, state in film.said if at >= played}
    assert said == {"paused"}, "the hook must not have shown that it played"
    assert await listed(tv) == []


@pytest.mark.parametrize("control", [True, False], ids=["hook", "mpris"])
async def test_a_film_that_pauses_itself_under_a_guard_goes_on_once(television, control):
    """What `Guard` is for: it pauses nothing, but the film loses the focus to the card and pauses itself
    (there is no compositor here: the test pauses it, once the card has had its answer)."""
    tv = television
    film, calls, glance = await showing(tv, "Guard", control=control)
    await glance.start()
    await taken(calls, "glance")
    await asyncio.sleep(0.3)
    film.set_status("Paused")
    await asyncio.sleep(QUIET)
    assert film.asked == [] and film.status == "Paused"
    await closed_again(calls, glance, "Guard")
    await until(lambda: film.status == "Playing", 5, "the film to go on")
    await assert_told(film, *([PLAY] if control else []), mpris=[] if control else ["Play"])
    assert await listed(tv) == []


async def test_a_film_whose_hook_trails_goes_on_once_after_the_overlay(television):
    """Nobody but the bridge touches it: what the MPRIS player says must not cost it its resume."""
    tv = television
    film, calls, glance = await showing(tv, "Begin", trails=TRAILS)
    await glance.start()
    await taken(calls, "glance")
    await asyncio.sleep(TRAILS + 0.3)
    assert film.status == "Paused"
    await closed_again(calls, glance, "Begin")
    await until(lambda: film.status == "Playing", 5, "the film to go on")
    await asyncio.sleep(TRAILS)
    await assert_told(film, ("pause", {}), PLAY)
    assert await listed(tv) == []


@pytest.mark.parametrize("answered", [False, True], ids=["before_the_answer", "after_the_answer"])
async def test_a_pause_through_the_bridge_while_begin_waits_for_a_launch_stays(television, answered):
    """An application that starts slowly keeps the bridge busy. `Begin` waits for it, and so does the pause
    that Home Assistant sends, which is the viewer's wherever it lands in between."""
    tv = television
    tv.install("io.github.shreyasajj.Couchside")
    film, calls, glance = await showing(tv, "Begin")
    launch = asyncio.create_task(tv.ha.command("focus", app="couchside"))
    await until(lambda: tv.launching() or launch.done(), 10, "the launch")
    assert not launch.done(), launch.exception()
    await glance.start()
    (call,) = await until(lambda: calls.begun("glance"), 5, "Begin")
    if answered:
        await taken(calls, "glance")
    pause = asyncio.create_task(tv.ha.command("pause", app="stremio"))
    await asyncio.sleep(0.5)
    assert bool(call.replied) is answered and film.asked == [], "both must still wait for the launch"
    tv.end_launch()
    with pytest.raises(BridgeRefused):
        await launch
    await pause
    await taken(calls, "glance")
    await assert_no_play(tv, film, await closed_again(calls, glance, "Begin"))
    assert await listed(tv) == []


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
