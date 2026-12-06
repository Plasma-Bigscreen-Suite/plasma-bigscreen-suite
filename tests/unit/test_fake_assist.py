import pytest

from bigscreen_contract import spec
from bigscreen_contract.fakes.assist import AssistModel

from .helpers import Asker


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
