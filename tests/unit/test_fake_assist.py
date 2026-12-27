import pytest

from bigscreen_contract import spec
from bigscreen_contract.fakes.assist import AssistModel

from .helpers import Asker, GatedPort, QuietPort


@pytest.fixture
def assist():
    return AssistModel()


@pytest.fixture
def ask(assist):
    return Asker(assist)


async def test_state_keys(assist):
    state = assist.get_state()
    for key, predicate in spec.ASSIST.state_keys.items():
        assert predicate(state[key]), key
    assert state["last_outcome"] is None


async def test_mute(assist, ask):
    assert await ask("set_muted", muted=True) == {"muted": True}
    assert assist.get_state()["microphone"] == {"available": True, "muted": True}
    assert await ask("set_muted", muted="yes") == "invalid_request"


async def test_wake_word(assist, ask):
    assert await ask("set_wake_word", enabled=False) == {
        "enabled": False,
        "mode": "local",
        "phrases": ["hey bigscreen"],
    }
    assert await ask("set_wake_word", enabled=True, mode="off") == "invalid_request"
    assert await ask("set_wake_word", enabled=True, mode="zz") == "invalid_request"
    assert (await ask("set_wake_word", enabled=True, mode="home_assistant"))["mode"] == "home_assistant"
    assert assist.get_state()["wake_word"]["enabled"] is True


async def test_unsupported_mode():
    ask = Asker(AssistModel(unsupported_modes=["local"]))
    assert await ask("set_wake_word", enabled=True, mode="local") == "unsupported"


@pytest.mark.parametrize("kw", [{"microphone": False}, {"home_assistant": False}])
async def test_activate_is_unavailable_without_a_microphone_or_home_assistant(kw):
    model = AssistModel(**kw)
    assert await Asker(model)("activate") == "unavailable"
    assert model.get_state()["pipeline"] is None or kw == {"microphone": False}


async def test_step_walks_a_session_to_done(assist, ask):
    assert await ask("activate", source="remote") == {}
    assert [assist.step() for _ in range(4)] == ["processing", "responding", "idle", "idle"]
    assert assist.get_state()["last_outcome"] == "done"
    assist.force_state("wake")
    assist.session = "wake"
    assert assist.step() == "listening" and assist.state == "wake"  # the forced state still shows
    assist.reset()
    assert assist.state == "idle"


@pytest.mark.parametrize("start", ["wake", "listening", "processing", "responding"])
async def test_cancel_from_each_state(assist, ask, start):
    assist.session = start
    assert await ask("cancel") == {}
    assert assist.state == "idle" and assist.get_state()["last_outcome"] == "cancelled"
    assert await ask("cancel") == {}


async def test_locked(assist, ask):
    await ask("activate")
    assist.set_locked(True)
    assert assist.state == "idle" and assist.last_outcome == "cancelled"
    assert await ask("activate") == "locked"


class Port(QuietPort):
    """A recording bridge; `during` runs inside `take`, before it answers."""

    def __init__(self):
        self.calls = []
        self.during = lambda: None

    async def take(self, owner, reason, wanted, adopt):
        self.calls.append(("take", owner, reason))
        self.during()
        return "i1"

    async def end(self, interruption):
        self.calls.append(("end", interruption))


TAKE = ("take", "assist", "assist_speech")


async def test_a_turn_holds_the_sound_from_its_start_to_its_end():
    port = Port()
    model = AssistModel(interruptions=port)
    ask = Asker(model)
    await ask("activate")
    await ask("activate")
    assert port.calls == [TAKE] and model.get_state()["features"] == ["sound_takeover"]
    assert model.get_state()["sound"] == "free"
    assert model.step() == "processing" and model.journal == []
    assert model.step() == "responding" and [event for event, _ in model.journal] == ["sound"]
    model.step()
    await model.settle()
    await ask("cancel")
    assert port.calls == [TAKE, ("end", "i1")]


async def test_nothing_is_spoken_while_the_sound_is_being_taken():
    port = Port()
    model = AssistModel(interruptions=port)
    seen = []
    port.during = lambda: seen.extend(model.step() for _ in range(3))
    await Asker(model)("activate")
    assert seen == ["processing"] * 3 and model.journal == []
    assert model.step() == "responding"


async def test_a_turn_that_ended_while_taking_gives_the_sound_back():
    port = Port()
    model = AssistModel(interruptions=port)
    port.during = lambda: model.set_locked(True)
    await Asker(model)("activate")
    assert model.state == "idle" and port.calls == [TAKE, ("end", "i1")] and model.hold is None


async def test_reset_gives_the_sound_back():
    port = Port()
    model = AssistModel(interruptions=port)
    await Asker(model)("activate")
    model.reset()
    await model.settle()
    assert port.calls == [TAKE, ("end", "i1")]


@pytest.mark.parametrize("gives", ["taken", None])
async def test_a_cancel_while_taking_is_carried_out(gives):
    port = GatedPort(gives)
    model = AssistModel(interruptions=port)
    ask = Asker(model)
    assert await port.during_take(ask("activate"), ask("cancel")) == ({}, {})
    await model.settle()
    assert port.calls == ["take"] + (["end taken"] if gives else [])
    assert model.state == "idle" and model.journal == [] and model.hold is None
    port.calls.clear()
    assert await ask("activate") == {} and model.state != "idle" and port.calls == ["take"]


async def test_other_commands_are_busy_while_taking():
    port = GatedPort()
    ask = Asker(AssistModel(interruptions=port))
    assert (await port.during_take(ask("activate"), ask("activate")))[1] == "busy"


async def test_a_reset_while_taking_gives_the_sound_back():
    port = GatedPort()
    model = AssistModel(interruptions=port)

    async def reset():
        model.reset()

    await port.during_take(Asker(model)("activate"), reset())
    assert model.state == "idle" and port.calls == ["take", "end taken"]
