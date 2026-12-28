import asyncio
import uuid

import pytest

from bigscreen_contract import spec
from bigscreen_contract.fakes.glance import GlanceModel

from .helpers import Asker, GatedPort, QuietPort

ORIGIN = "http://127.0.0.1:8123"
IMAGE = {"type": "image", "url": f"{ORIGIN}/a.jpg"}
CAMERA = {"type": "camera", "entity": "camera.door", "sources": [{"kind": "snapshot", "url": f"{ORIGIN}/s"}]}


class Clock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now


class Port(QuietPort):
    """A recording bridge: Begin, Guard, End and Requests.Glance."""

    def __init__(self, model_ref):
        self.calls = []
        self.reasons = []
        self.model_ref = model_ref
        self.reply = {"ok": True, "result": {"delivered": True}}

    async def take(self, owner, reason, wanted, adopt):
        self.reasons.append(reason)
        self.calls.append(("take", owner, self.model_ref[0].state))
        return f"i{len(self.calls)}"

    async def guard(self, owner, reason):
        self.reasons.append(reason)
        self.calls.append(("guard", owner, self.model_ref[0].state))
        return f"i{len(self.calls)}"

    async def end(self, interruption):
        self.calls.append(("end", interruption, self.model_ref[0].state))

    async def glance(self, request):
        self.calls.append(("request", request["command"], request["arguments"]))
        return self.reply


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def port():
    return Port([None])


@pytest.fixture
def glance(clock, port):
    model = GlanceModel(
        trusted_origins=[ORIGIN + "/"], interruptions=port, requests=port, clock=clock, wall=clock
    )
    port.model_ref[0] = model
    return model


@pytest.fixture
def ask(glance):
    return Asker(glance)


def note(title="Hello", **kw):
    return {"content": {"type": "notification", "title": title}, **kw}


async def test_show_notification(glance, ask):
    result = await ask("show", **note(duration=10))
    state = glance.get_state()
    assert state["state"] == "passive" and result == {"overlay_id": state["active"]["overlay_id"]}
    assert state["active"]["content_type"] == "notification" and state["active"]["expires_at"] == 1010
    assert state["queued"] == 0 and state["experience"] is None and state["interruption"] is False


async def test_duration_expires_and_the_next_one_shows(glance, ask, clock):
    await ask("show", **note("a", duration=1))
    await ask("show", **note("b", duration=0))
    clock.now += 1
    glance.advance()
    assert glance.get_state()["active"]["title"] == "b" and glance.get_state()["active"]["expires_at"] is None
    glance.advance()
    assert glance.state == "passive"


async def test_queue_fifo_and_limit(glance, ask):
    for i in range(9):
        await ask("show", **note(f"n{i}"))
    assert glance.get_state()["queued"] == 8
    assert await ask("show", **note("tenth")) == "busy"
    await ask("dismiss")
    assert glance.get_state()["active"]["title"] == "n1"


async def test_key_replaces_in_place(glance, ask):
    first = await ask("show", **note("old", key="door"))
    await ask("show", **note("queued", key="other"))
    again = await ask("show", **note("new", key="door"))
    assert again == first and glance.get_state()["active"]["title"] == "new"
    queued = await ask("show", **note("other new", key="other"))
    assert glance.get_state()["queued"] == 1 and queued["overlay_id"] == glance.queue[0].overlay_id


async def test_preemption_keeps_the_remaining_time(glance, ask, clock):
    low = await ask("show", **note("low", duration=10))
    clock.now += 4
    await ask("show", **note("high", priority=90))
    assert glance.get_state()["active"]["title"] == "high" and glance.queue[0].remaining == 6
    await ask("dismiss")
    assert glance.get_state()["active"]["overlay_id"] == low["overlay_id"]
    assert glance.get_state()["active"]["expires_at"] == clock.now + 6


async def test_preemption_refused_when_the_queue_is_full(glance, ask):
    for i in range(9):
        await ask("show", **note(f"n{i}"))
    assert await ask("show", **note("high", priority=99)) == "busy"


async def test_fullscreen_with_pause_media_takes_the_sound_before_focus(glance, ask, port):
    await ask("show", content=IMAGE, presentation="fullscreen", pause_media=True)
    assert port.calls == [("take", "glance", "idle")] and port.reasons == ["glance_fullscreen"]
    assert glance.get_state()["interruption"] is True and glance.state == "fullscreen"
    await ask("dismiss")
    assert port.calls[-1] == ("end", "i1", "idle")


@pytest.mark.parametrize(
    "stored, asked, call",
    [
        (None, {}, "take"),  # a settings file without the key
        (True, {}, "take"),
        (False, {}, "guard"),
        (False, {"pause_media": True}, "take"),
        (None, {"pause_media": False}, "guard"),
    ],
)
async def test_the_stored_default_stands_in_for_an_absent_pause_media(clock, port, stored, asked, call):
    kw = {} if stored is None else {"default_pause_media": stored}
    model = port.model_ref[0] = GlanceModel(interruptions=port, clock=clock, wall=clock, **kw)
    await Asker(model)("show", **note(presentation="fullscreen", **asked))
    assert [c[0] for c in port.calls] == [call]


async def test_the_quick_menu_is_always_a_guard(glance, ask, port):
    await ask("open", experience="tv-controls")
    assert port.calls == [("guard", "glance", "idle")]
    await ask("dismiss")
    show = {"content": {"type": "experience", "experience": "tv-controls"}, "presentation": "fullscreen"}
    await ask("show", pause_media=True, **show)
    assert [c[0] for c in port.calls] == ["guard", "end", "guard"]


@pytest.mark.parametrize("experience", ["timer", "weather"])
async def test_a_silent_card_takes_the_sound_only_fullscreen(glance, ask, port, experience):
    params = {a.name: a.example for a in spec.EXPERIENCE_PARAMS[experience]}
    for asked in ({}, {"pause_media": False}, {"presentation": "interactive"}):
        await ask("open", experience=experience, params=params, **asked)
        assert glance.get_state()["active"]["content_type"] == experience
        await ask("dismiss")
    assert [c[0] for c in port.calls] == ["take", "end", "guard", "end", "guard", "end"]
    passive = await ask("open", experience=experience, params=params, presentation="passive")
    content = {"type": "experience", "experience": experience, "params": params}
    assert passive == await ask("show", content=content) == "invalid_request"
    glance.set_locked(True)
    assert await ask("open", experience=experience, params=params) == "locked"


async def test_interactive_to_fullscreen_takes_the_sound_and_then_ends_the_guard(glance, ask, port):
    await ask("show", content=IMAGE, presentation="interactive")
    await ask("expand")
    assert [c[:2] for c in port.calls] == [("guard", "glance"), ("take", "glance"), ("end", "i1")]
    assert port.reasons == ["glance_interactive", "glance_fullscreen"]
    await ask("dismiss")
    assert port.calls[-1] == ("end", "i2", "idle") and len(port.calls) == 4


async def test_a_failed_take_keeps_the_guard(glance, ask, port):
    async def fails(owner, reason, wanted, adopt):
        port.calls.append(("take", owner, None))

    port.take = fails
    await ask("show", content=IMAGE, presentation="interactive")
    await ask("expand")
    assert [c[0] for c in port.calls] == ["guard", "take"] and glance.state == "fullscreen"
    assert glance.get_state()["interruption"] is True
    await ask("dismiss")
    assert port.calls[2:] == [("end", "i1", "idle")]


@pytest.fixture
def gated(clock):
    port = GatedPort()
    model = GlanceModel(interruptions=port, clock=clock, wall=clock)
    return port, model, Asker(model)


@pytest.mark.parametrize("arguments", [{}, {"all": True}])
async def test_a_dismiss_while_taking_maps_nothing(gated, arguments):
    port, model, ask = gated
    shown, dismissed = await port.during_take(
        ask("show", **note(presentation="fullscreen")), ask("dismiss", **arguments)
    )
    assert shown["overlay_id"] and dismissed == {}
    assert port.calls == ["take", "end taken"] and model.state == "idle" and model.journal == []
    await ask("show", **note(presentation="fullscreen"))
    assert model.state == "fullscreen" and port.calls[2:] == ["take"]


async def test_a_dismiss_while_taking_brings_the_preempted_overlay_back(gated):
    port, model, ask = gated
    await ask("show", **note("low", priority=1))
    high = note("high", priority=90, presentation="fullscreen")
    await port.during_take(ask("show", **high), ask("dismiss"))
    assert model.get_state()["active"]["title"] == "low" and model.state == "passive"


async def test_a_dismiss_while_an_expanded_overlay_takes(gated):
    port, model, ask = gated
    await ask("show", **note(presentation="interactive"))
    model.journal.clear()
    assert await port.during_take(ask("expand"), ask("dismiss")) == ({}, {})
    assert port.calls == ["guard", "take", "end guarded", "end taken"]
    assert model.state == "idle" and model.journal == []


async def test_a_lock_while_taking_maps_nothing(gated):
    port, model, ask = gated

    async def lock():
        model.set_locked(True)

    await port.during_take(ask("show", **note(presentation="fullscreen")), lock())
    assert port.calls == ["take", "end taken"] and model.state == "idle" and model.journal == []


# --- the stack: what is on screen and what is suspended below it (section 5) ----------------------

BELOW = note("below", presentation="fullscreen", priority=10)


def over(presentation="passive", priority=90, **kw):
    return note("above", presentation=presentation, priority=priority, **kw)


def names(port):
    return [call[0] for call in port.calls]


def shown(model):
    return model.get_state()["active"]["title"], model.state


async def test_a_takeover_goes_on_under_a_passive_overlay(glance, ask, port):
    await ask("show", **BELOW)
    await ask("show", **over())
    state = glance.get_state()
    assert state["state"] == "passive" and state["interruption"] is True and state["sound"] == "free"
    await ask("expand")  # the takeover below covers this one too
    await ask("minimize")
    await ask("dismiss")
    assert shown(glance) == ("below", "fullscreen") and names(port) == ["take"]
    await ask("dismiss")
    assert port.calls[1:] == [("end", "i1", "idle")]


@pytest.mark.parametrize(
    "above, then",
    [
        (over(), ["end"]),
        (over("fullscreen"), []),  # it needs the takeover itself
        (over("interactive"), ["guard", "end"]),
    ],
)
async def test_the_one_below_is_dismissed_first(glance, ask, port, above, then):
    below = await ask("show", **BELOW)
    await ask("show", **above)
    assert names(port) == ["take"]
    await ask("dismiss", overlay_id=below["overlay_id"])
    assert names(port) == ["take", *then] and glance.state == above["presentation"]
    await ask("dismiss")
    ends = [call[1] for call in port.calls if call[0] == "end"]
    assert ends == (["i1", "i2"] if "guard" in then else ["i1"])


async def test_without_a_guard_the_takeover_stays_until_what_is_shown_closes(glance, ask, port):
    async def busy(owner, reason):
        port.calls.append(("guard",))

    port.guard = busy
    below = await ask("show", **BELOW)
    await ask("show", **over("interactive"))
    await ask("dismiss", overlay_id=below["overlay_id"])
    assert names(port) == ["take", "guard"] and glance.get_state()["sound"] == "free"
    await ask("dismiss")
    assert port.calls[2:] == [("end", "i1", "idle")]


async def test_one_takeover_for_a_stack_of_three(glance, ask, port):
    await ask("show", **BELOW)
    await ask("show", **over("fullscreen", 50, pause_media=False))
    await ask("show", **over())
    for title, state in (("above", "fullscreen"), ("below", "fullscreen")):
        await ask("dismiss")
        assert shown(glance) == (title, state) and names(port) == ["take"]
    await ask("dismiss")
    assert names(port) == ["take", "end"]


@pytest.mark.parametrize("pause, state", [(True, "fullscreen"), (False, "passive")])
async def test_the_takeover_goes_to_a_suspended_overlay_that_needs_it(glance, ask, port, pause, state):
    below = await ask("show", **BELOW)
    await ask("show", **over("fullscreen", 50, pause_media=pause))
    await ask("show", **over())
    await ask("dismiss", overlay_id=below["overlay_id"])
    assert names(port) == (["take"] if pause else ["take", "end"])
    await ask("dismiss")
    assert shown(glance) == ("above", state)
    await ask("dismiss")
    assert names(port) == ["take", "end"]


async def test_a_guard_ends_once_the_one_above_has_the_sound(glance, ask, port, clock):
    await ask("show", **{**BELOW, "presentation": "interactive"})
    await ask("show", **over("fullscreen", duration=2))
    assert [call[:2] for call in port.calls] == [("guard", "glance"), ("take", "glance"), ("end", "i1")]
    clock.now += 2
    glance.advance()
    await glance.settle()
    assert shown(glance) == ("below", "passive") and port.calls[3:] == [("end", "i2", "passive")]


async def test_a_takeover_goes_down_to_one_that_got_none(glance, ask, port):
    take = port.take

    async def busy(*_):
        port.calls.append(("busy",))

    port.take = busy
    await ask("show", **BELOW)
    port.take = take
    await ask("show", **over("fullscreen"))
    await ask("dismiss")
    assert names(port) == ["busy", "take"] and glance.get_state()["sound"] == "free"
    await ask("dismiss")
    assert names(port) == ["busy", "take", "end"]


@pytest.mark.parametrize("arguments", [{"all": True}, None])
async def test_a_suspended_takeover_ends_with_everything(glance, ask, port, arguments):
    await ask("show", **BELOW)
    await ask("show", **over())
    if arguments:
        await ask("dismiss", **arguments)
    else:
        glance.set_locked(True)
        await glance.settle()
    assert glance.state == "idle" and port.calls[1:] == [("end", "i1", "idle")]


async def test_a_dismiss_while_the_one_above_takes_leaves_the_guard_below(gated):
    port, model, ask = gated
    await ask("show", **{**BELOW, "presentation": "interactive"})
    await port.during_take(ask("show", **over("fullscreen")), ask("dismiss"))
    assert shown(model) == ("below", "interactive") and port.calls == ["guard", "take", "end taken"]
    await ask("dismiss")
    assert port.calls[3:] == ["end guarded"]


def unanswered(port, glance):
    """Let takes get no answer in time; the offers of a late one. `released` is recorded too."""
    offers = []

    async def nothing(owner, reason, wanted, adopt):
        port.calls.append(("asked",))
        offers.append(adopt)

    async def released():
        port.calls.append(("released", glance.state))

    port.take, port.released = nothing, released
    return offers


async def test_a_list_waits_until_what_asked_has_ended(glance, ask, port):
    unanswered(port, glance)
    await ask("show", **BELOW)
    await ask("show", **over("interactive"))
    await glance.settle()  # as the adapter's timer does at any time
    assert names(port) == ["asked", "guard"]
    await ask("dismiss")
    assert shown(glance) == ("below", "fullscreen")  # as it was, and it does not ask again
    assert port.calls[2:] == [("end", "i2", "fullscreen")]
    await ask("dismiss")
    assert port.calls[3:] == [("released", "idle")]


async def test_a_list_does_not_follow_the_take_of_one_that_preempts(glance, ask, port):
    take = port.take
    unanswered(port, glance)
    port.take = take
    await ask("show", **{**BELOW, "presentation": "interactive"})
    queued = await ask("show", **note("queued", priority=1))
    await ask("dismiss", overlay_id=queued["overlay_id"])
    await ask("show", **over("fullscreen"))
    assert names(port) == ["guard", "take", "end"]
    await ask("dismiss")
    assert port.calls[3:] == [("end", "i2", "passive"), ("released", "passive")]


@pytest.mark.parametrize("above, guards", [("passive", []), ("interactive", ["i2"])])
async def test_a_suspended_overlay_adopts_its_late_reply(glance, ask, port, above, guards):
    offers = unanswered(port, glance)
    await ask("show", **BELOW)
    await ask("show", **over(above))
    assert glance.get_state()["sound"] is None and offers[0]("late") is True
    await glance.settle()
    assert [call[1] for call in port.calls if call[0] == "end"] == guards
    assert glance.get_state()["sound"] == "free"
    await ask("dismiss")
    assert shown(glance) == ("below", "fullscreen")
    await ask("dismiss")
    assert port.calls[-2:] == [("end", "late", "idle"), ("released", "idle")]


async def test_a_late_reply_is_refused_when_another_takeover_is_held(glance, ask, port):
    take = port.take
    offers = unanswered(port, glance)
    await ask("show", **BELOW)
    port.take = take
    await ask("show", **over("fullscreen"))
    assert offers[0]("late") is False and glance.get_state()["sound"] == "free"


async def test_a_late_reply_during_the_guard_of_the_one_above(glance, ask, port):
    offers = unanswered(port, glance)
    await ask("show", **BELOW)
    guard = port.guard

    async def slow(*asked):
        assert offers[0]("late") is True
        return await guard(*asked)

    port.guard = slow
    await ask("show", **over("interactive"))
    assert names(port) == ["asked", "guard", "end"] and port.calls[2][1] == "i2"
    assert glance.get_state()["sound"] == "free" and glance.state == "interactive"


async def test_an_expanded_overlay_that_waits_loses_its_guard_when_it_is_covered(glance, ask, port):
    unanswered(port, glance)
    await ask("show", **{**BELOW, "presentation": "interactive"})
    await ask("expand")
    await ask("show", **over())
    assert port.calls[2:] == [("end", "i1", "passive")]
    await ask("dismiss")
    assert shown(glance) == ("below", "fullscreen") and len(port.calls) == 3


# --- from a takeover to a guard -----------------------------------------------------------------


async def expanded(ask, **kw):
    await ask("show", **note("below", presentation="interactive", priority=10, **kw))
    await ask("expand")


@pytest.mark.parametrize("command", ["minimize", "toggle"])
async def test_minimized_to_interactive_guards_and_then_ends_the_takeover(glance, ask, port, command):
    await expanded(ask)
    guard, seen = port.guard, []

    async def slow(*asked):
        seen.append((glance.get_state()["sound"], glance.get_state()["interruption"]))
        return await guard(*asked)

    port.guard = slow
    await ask(command)
    assert names(port) == ["guard", "take", "end", "guard", "end"] and port.calls[-1][1] == "i2"
    assert seen == [("free", True)] and glance.state == "interactive"
    assert glance.get_state()["sound"] is None and glance.get_state()["interruption"] is True
    await ask("expand")
    assert names(port)[5:] == ["take", "end"] and glance.get_state()["sound"] == "free"


async def test_minimized_over_one_that_needs_it_keeps_the_takeover(glance, ask, port):
    take = port.take
    unanswered(port, glance)
    await ask("show", **BELOW)
    port.take = take
    await ask("show", **over("interactive"))
    await ask("expand")  # so the one on screen has the takeover
    calls = ["asked", "guard", "take", "end"]
    await ask("minimize")
    assert names(port) == calls and glance.state == "interactive"
    assert glance.get_state()["sound"] == "free"
    await ask("dismiss")
    assert shown(glance) == ("below", "fullscreen") and names(port) == calls


async def test_the_takeover_ends_with_the_one_below_that_it_was_kept_for(glance, ask, port):
    take = port.take
    unanswered(port, glance)
    below = await ask("show", **BELOW)
    port.take = take
    await ask("show", **over("interactive"))
    await ask("expand")
    await ask("minimize")  # the one on screen has the takeover, and only the one below needs it
    await ask("dismiss", overlay_id=below["overlay_id"])
    assert names(port) == ["asked", "guard", "take", "end", "guard", "end"]
    assert port.calls[-1][1] == "i3" and glance.state == "interactive"
    assert glance.get_state()["sound"] is None and glance.get_state()["interruption"] is True


async def test_minimized_without_a_guard_keeps_the_takeover(glance, ask, port):
    await expanded(ask)

    async def busy(*_):
        port.calls.append(("busy",))

    port.guard = busy
    await ask("minimize")
    assert names(port)[3:] == ["busy"] and glance.get_state()["sound"] == "free"
    await ask("dismiss")
    assert port.calls[4:] == [("end", "i2", "idle")]


async def test_minimized_before_the_answer_refuses_a_late_one(glance, ask, port):
    offers = unanswered(port, glance)
    await expanded(ask)
    await ask("minimize")
    assert names(port) == ["guard", "asked"] and offers[0]("late") is False  # the guard is still held
    await ask("dismiss")
    assert port.calls[2:] == [("end", "i1", "idle"), ("released", "idle")]


async def test_the_takeover_is_told_until_the_guard_for_the_one_on_screen_is_answered(glance, ask, port):
    below = await ask("show", **BELOW)
    await ask("show", **over("interactive"))
    guard, seen = port.guard, []

    async def slow(*asked):
        seen.append((glance.get_state()["sound"], glance.get_state()["interruption"]))
        return await guard(*asked)

    port.guard = slow
    await ask("dismiss", overlay_id=below["overlay_id"])
    assert seen == [("free", True)] and names(port) == ["take", "guard", "end"]
    assert glance.get_state()["sound"] is None


async def test_a_direct_experience_goes_back_to_what_it_was_expanded_from(glance, ask):
    params = {a.name: a.example for a in spec.EXPERIENCE_PARAMS["timer"]}
    await ask("open", experience="timer", params=params, presentation="interactive")
    await ask("expand")
    await ask("minimize")
    assert glance.state == "interactive"
    await ask("minimize")
    assert glance.state == "idle"


async def test_a_timer_lasts_whole_seconds(ask):
    params = {"ends_at": 1e9, "duration": 1.5}
    assert await ask("open", experience="timer", params=params) == "invalid_request"
    assert "overlay_id" in await ask("open", experience="timer", params={**params, "duration": 2})


async def test_only_a_take_that_is_held_says_something_about_the_sound(glance, ask, port):
    port.output = "busy"
    assert glance.get_state()["sound"] is None
    await ask("show", content=IMAGE, presentation="interactive")
    assert glance.get_state()["interruption"] is True and glance.get_state()["sound"] is None  # a guard
    offers = []

    async def silent(owner, reason, wanted, adopt):
        offers.append(adopt)

    port.take = silent
    await ask("expand")
    assert glance.state == "fullscreen" and glance.get_state()["sound"] is None  # still the guard
    assert offers[0]("late") is True and glance.get_state()["sound"] == "busy"
    await ask("minimize")
    assert glance.get_state()["sound"] is None


async def test_a_take_answered_in_time_says_what_it_got(glance, ask, port):
    await ask("show", content=IMAGE, presentation="fullscreen")
    assert glance.get_state()["sound"] == "free"
    await ask("dismiss")
    assert glance.get_state()["sound"] is None


async def test_a_late_reply_is_refused_as_soon_as_the_overlay_is_gone(glance, ask, port):
    offers = []

    async def silent(owner, reason, wanted, adopt):
        offers.append(adopt)

    port.take = silent
    await ask("show", content=IMAGE, presentation="fullscreen")
    glance.set_locked(True)  # and `settle` has not run
    assert glance.active is None and offers[0]("late") is False and glance.pending_ends == []


async def test_the_guard_is_not_ended_while_the_sound_is_being_taken(glance, ask, port):
    await ask("show", content=IMAGE, presentation="interactive")
    take = port.take

    async def slow(owner, reason, *late):
        await glance.settle()  # as the adapter's timer does at any time
        assert port.calls == [("guard", "glance", "idle")]
        return await take(owner, reason, *late)

    port.take = slow
    await ask("expand")
    assert [c[0] for c in port.calls] == ["guard", "take", "end"]


async def test_focus_without_pause_media_is_a_guard(glance, ask, port):
    await ask("show", content=CAMERA, pause_media=False)
    assert port.calls == []
    await ask("expand")
    assert port.calls == [("guard", "glance", "passive")] and glance.state == "fullscreen"
    await ask("expand")
    assert len(port.calls) == 1
    await ask("minimize")
    assert port.calls[-1] == ("end", "i1", "passive") and glance.state == "passive"


async def test_pause_media_is_ignored_without_a_bridge(clock):
    model = GlanceModel(trusted_origins=[ORIGIN], clock=clock, wall=clock)
    ask = Asker(model)
    await ask("show", content=IMAGE, presentation="fullscreen", pause_media=True)
    assert model.state == "fullscreen" and model.get_state()["interruption"] is False
    await ask("dismiss")
    assert model.state == "idle"
    assert await ask("show", content={"type": "camera", "entity": "camera.door"}) == "unavailable"


async def test_expand_minimize_and_errors(glance, ask):
    assert await ask("expand") == "not_found"
    shown = await ask("show", **note(expandable=False))
    assert await ask("expand") == "invalid_request"
    assert await ask("toggle") == "invalid_request"
    assert await ask("expand", overlay_id="zz") == "not_found"
    await ask("dismiss", overlay_id=shown["overlay_id"])
    assert glance.state == "idle"


async def test_open_and_minimize_dismisses_a_direct_experience(glance, ask):
    result = await ask("open", experience="tv-controls")
    state = glance.get_state()
    assert state["state"] == "fullscreen" and state["experience"] == "tv-controls" and result["overlay_id"]
    await ask("show", **note(priority=100))
    assert glance.get_state()["queued"] == 1  # a person's experience is never preempted
    await ask("minimize")
    assert glance.get_state()["active"]["title"] == "Hello"


async def test_open_errors(glance, ask):
    assert await ask("open", experience="nope") == "not_found"
    assert await ask("open", experience="dashboard", params={"url": f"{ORIGIN}/d"}) == "unsupported"
    assert await ask("open", experience="image", params={}) == "invalid_request"
    assert await ask("open", experience="image", params={"url": "https://evil.example/x"}) == "untrusted"
    assert "dashboard" not in [e["id"] for e in glance.get_state()["experiences"]]


async def test_dashboard_in_a_build_with_a_web_engine(clock):
    model = GlanceModel(trusted_origins=[ORIGIN], dashboard=True, clock=clock, wall=clock)
    assert "dashboard" in [e["id"] for e in model.get_state()["experiences"]]
    reply = await Asker(model)("open", experience="dashboard", params={"url": f"{ORIGIN}/d"})
    assert reply["overlay_id"] and model.get_state()["active"]["content_type"] == "experience"


async def test_toggle(glance, ask):
    assert await ask("toggle") == "not_found"
    await ask("show", **note())
    await ask("toggle")
    assert glance.state == "fullscreen"
    await ask("toggle")
    assert glance.state == "passive"
    await ask("dismiss")
    await ask("open", experience="camera", params={"entity": "camera.door", "sources": CAMERA["sources"]})
    await ask("toggle")
    assert glance.state == "idle"


async def test_dismiss_variants(glance, ask):
    assert await ask("dismiss") == {}
    await ask("show", **note("a"))
    queued = await ask("show", **note("b"))
    await ask("show", **note("c"))
    await ask("dismiss", overlay_id=queued["overlay_id"])
    assert glance.get_state()["queued"] == 1
    assert await ask("dismiss", overlay_id="zz") == "not_found"
    await ask("dismiss", all=True)
    assert glance.state == "idle" and glance.get_state()["queued"] == 0
    assert await ask("dismiss", all=True) == {}


async def test_untrusted_urls(glance, ask):
    assert await ask("show", content={"type": "image", "url": "https://evil.example/x"}) == "untrusted"
    camera = {**CAMERA, "sources": [{"kind": "hls", "url": "https://evil.example/x"}]}
    assert await ask("show", content=camera) == "untrusted"


async def test_camera_without_sources_is_forwarded(glance, ask, port):
    result = await ask("show", content={"type": "camera", "entity": "camera.door"})
    assert result == {"overlay_id": None, "forwarded": True}
    assert port.calls[0][:2] == ("request", "show") and glance.state == "idle"
    port.reply = {"ok": False, "error": {"code": "unavailable", "message": "x"}}
    assert await ask("open", experience="camera", params={"entity": "camera.door"}) == "unavailable"
    cameras = {"cameras": [{"entity": "camera.a"}, CAMERA | {"entity": "camera.b"}]}
    cameras["cameras"][1].pop("type")
    assert await ask("open", experience="cameras", params=cameras) == "unavailable"


async def test_experience_content_through_show(glance, ask):
    await ask("show", content={"type": "experience", "experience": "tv-controls"}, presentation="fullscreen")
    assert glance.get_state()["experience"] == "tv-controls"
    assert await ask("show", content={"type": "experience", "experience": "zz"}) == "not_found"


async def test_lock_refuses_private_content_and_dismisses(glance, ask, port):
    await ask("show", content=IMAGE, presentation="fullscreen", pause_media=True)
    await ask("show", **note("queued"))
    glance.set_locked(True)
    assert glance.state == "idle" and glance.get_state()["queued"] == 0
    await glance.settle()
    assert port.calls[-1][0] == "end"
    for content in (IMAGE, CAMERA, {"type": "notification", "title": "x", "message": "y"}):
        assert await ask("show", content=content) == "locked"
    assert await ask("open", experience="tv-controls") == "locked"
    assert await ask("show", content={"type": "experience", "experience": "tv-controls"}) == "locked"
    sensor = {"type": "sensor", "title": "t", "items": [{"label": "a", "value": 1}]}
    assert "overlay_id" in await ask("show", content=sensor)


async def test_expiry_of_a_focused_overlay_ends_its_interruption(glance, ask, port, clock):
    await ask("show", content=IMAGE, presentation="fullscreen", pause_media=True, duration=2)
    clock.now += 2
    glance.advance()
    assert glance.state == "idle" and glance.pending_ends == ["i1"]
    await glance.settle()
    assert port.calls[-1] == ("end", "i1", "idle")


async def test_expires_at_does_not_count_as_a_change(glance, ask, clock):
    await ask("show", **note(duration=100))
    changes = []
    glance.on_change = lambda: changes.append(1)
    clock.now += 1
    glance.advance()
    assert changes == []


async def test_reset(glance, ask):
    await ask("show", **note("a"))
    await ask("show", **note("b"))
    glance.reset()
    assert glance.state == "idle" and glance.get_state()["queued"] == 0
    glance.reset()
    glance.set_locked(True)


# --- cards (section 2) --------------------------------------------------------------------------

REF, OTHER = "a" * 22, "b" * 22


def card(**extra):
    return {**spec.CARD_EXAMPLES["list"], **extra}


def choices(**extra):
    items = [{"label": "One", "ref": REF}, {"label": "Two"}]
    return card(items=items, actions=[{"label": "More", "ref": OTHER}], expires=60, **extra)


async def test_a_card_and_what_get_state_says(glance, ask):
    state = glance.get_state()
    assert state["card_schema"] == 1 and state["card_layouts"] == list(spec.CARD_LAYOUTS)
    assert {"cards", "card_select"} <= set(state["features"])
    await ask("show", content=card(title="Answer"))
    active = glance.get_state()["active"]
    assert active["content_type"] == "card" and active["title"] == "Answer"
    assert await ask("open", experience="card") == "not_found"


async def test_card_refusals(glance, ask):
    assert await ask("show", content=card(schema=2, later=1)) == "unsupported"
    assert await ask("show", content=card(layout="table")) == "unsupported"
    for malformed in ({"later": 1}, {"schema": "1"}, {"layout": 5}, {"unit": "W"}):
        assert await ask("show", content=card(**malformed)) == "invalid_request"
    untrusted = {"label": "x", "image": "https://evil.example/x"}
    assert "overlay_id" in await ask("show", content=card(layout="poster_grid", items=[untrusted]))
    glance.set_locked(True)
    assert await ask("show", content=card()) == "locked"


@pytest.mark.parametrize(
    "duration, expires, left", [(0, 60, 60), (10, 60, 10), (100, 60, 60), (0, None, None)]
)
async def test_a_card_goes_at_the_earlier_end(glance, ask, clock, duration, expires, left):
    extra = {} if expires is None else {"expires": expires}
    await ask("show", content=card(**extra), duration=duration)
    ends = glance.get_state()["active"]["expires_at"]
    assert ends == (None if left is None else clock.now + left)


async def test_a_delivered_selection_dismisses_the_card(glance, ask, port):
    shown = await ask("show", content=choices(), presentation="interactive")
    port.calls.clear()
    assert await glance.select(OTHER) is True
    arguments = {"overlay_id": shown["overlay_id"], "ref": OTHER}
    assert port.calls == [("request", "select", arguments), ("end", "i1", "idle")]


async def test_an_undelivered_selection_keeps_the_card(glance, ask, port):
    await ask("show", content=choices(), presentation="interactive")
    for port.reply in (None, {"ok": False, "error": {"code": "unavailable", "message": "x"}}):
        assert await glance.select(REF) is False
    assert glance.state == "interactive"
    glance.requests = None
    assert await glance.select(REF) is False


async def test_only_a_ref_on_a_focused_card_can_be_selected(glance, ask):
    for show in (None, {"content": card()}, {"content": choices()}):
        if show is not None:
            await ask("show", key="c", **show)
        with pytest.raises(ValueError, match="no card with this ref"):
            await glance.select(REF)
    await ask("expand")
    assert await glance.select(REF) is True


async def test_a_double_press_sends_one_request(glance, ask, port):
    await ask("show", content=choices(), presentation="interactive")
    asked, answer = asyncio.Event(), asyncio.Event()

    async def slow(request):
        asked.set()
        await answer.wait()
        return port.reply

    port.glance = slow
    first = asyncio.create_task(glance.select(REF))
    await asked.wait()
    assert await glance.select(REF) is False
    await ask("dismiss")  # it left the screen meanwhile
    await ask("show", **note("next"))
    answer.set()
    assert await first is True and glance.get_state()["active"]["title"] == "next"


async def test_only_glance_has_something_to_select():
    from bigscreen_contract.fakes.ambient import AmbientModel

    with pytest.raises(ValueError, match="no card"):
        await AmbientModel().select(REF)


@pytest.mark.parametrize("queued", [False, True])
async def test_a_keyed_show_applies_the_new_time(glance, ask, clock, queued):
    if queued:
        await ask("show", **note("first", duration=0))
    await ask("show", key="k", **note(duration=0))
    clock.now += 100
    await ask("show", key="k", content=card(expires=60), duration=0)
    if queued:
        await ask("dismiss")
    assert glance.get_state()["active"]["expires_at"] == clock.now + 60
    clock.now += 30
    await ask("show", key="k", content=card(expires=60), duration=0)
    clock.now += 59
    glance.advance()
    assert glance.state == "passive"  # the timer it replaced is gone
    clock.now += 1
    glance.advance()
    assert glance.state == "idle"


async def test_a_keyed_show_without_an_end_removes_the_old_one(glance, ask, clock):
    await ask("show", key="k", **note(duration=5))
    await ask("show", key="k", **note(duration=0))
    clock.now += 10
    glance.advance()
    assert glance.state == "passive" and glance.get_state()["active"]["expires_at"] is None


async def test_every_selection_has_its_own_uuid(glance, ask):
    seen = []

    async def record(request):
        seen.append(uuid.UUID(request["request_id"]))
        return None

    await ask("show", content=choices(), presentation="interactive")
    glance.requests.glance = record
    await glance.select(REF)
    await glance.select(REF)
    assert len(set(seen)) == 2


async def test_a_chart_value_too_large_for_a_double_is_malformed(ask):
    content = {**spec.CARD_EXAMPLES["chart"], "items": [{"label": "x", "value": 10**400}]}
    assert await ask("show", content=content) == "invalid_request"
