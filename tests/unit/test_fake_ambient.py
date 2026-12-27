import pytest

from bigscreen_contract import spec
from bigscreen_contract.fakes.ambient import AmbientModel

from .helpers import Asker, GatedPort, QuietPort


@pytest.fixture
def ambient():
    return AmbientModel()


@pytest.fixture
def ask(ambient):
    return Asker(ambient)


async def test_start_stop_next(ambient, ask):
    assert await ask("next") == "not_ready"
    assert await ask("start", reason="remote") == {}
    assert ambient.state == "active" and ambient.get_state()["current"]["title"] == "Lake at dawn"
    await ask("next")
    assert ambient.get_state()["current"]["kind"] == "video"
    await ask("stop")
    assert ambient.state == "idle" and ambient.get_state()["current"] is None
    assert await ask("start", reason="Bad Reason") == "invalid_request"


async def test_configure_round_trips_every_key(ambient, ask):
    for arg in spec.AMBIENT.commands["configure"].args:
        value = arg.example if arg.name != "collection" else "mountains"
        assert await ask("configure", **{arg.name: value}) == {arg.name: value}
    state = ambient.get_state()
    assert state["collection"] == "mountains" and state["interval"] == 60
    assert state["immich"]["albums"] == [spec.ALBUM_ID]
    assert set(state["immich"]) <= set(spec.IMMICH_KEYS)
    for key, predicate in spec.AMBIENT.state_keys.items():
        assert predicate(state[key]), key


async def test_nothing_is_held_without_a_bridge(ambient, ask):
    await ask("start")
    assert ambient.get_state()["sound"] is None and ambient.get_state()["features"] == ["sound_takeover"]


async def test_configure_rules(ambient, ask):
    assert await ask("configure", collection="nope") == "not_found"
    assert await ask("configure", interval=4) == "invalid_request"
    assert await ask("configure", taken_after=None) == {"taken_after": None}


async def test_lock_refuses_start_and_stops_a_session(ambient, ask):
    await ask("start")
    ambient.set_locked(True)
    assert ambient.state == "idle"
    assert await ask("start") == "locked"
    ambient.set_locked(False)
    await ask("start")
    ambient.reset()
    assert ambient.state == "idle"


class Port(QuietPort):
    """A recording bridge; `during` runs inside `take`, before it answers."""

    output = "busy"

    def __init__(self):
        self.calls = []
        self.during = lambda: None

    async def take(self, owner, reason, wanted, adopt):
        self.calls.append(("take", owner, reason))
        self.during()
        return "i1"

    async def end(self, interruption):
        self.calls.append(("end", interruption))


TAKE = ("take", "ambient", "ambient_manual")


async def test_a_start_takes_the_sound_and_a_stop_gives_it_back():
    port = Port()
    model = AmbientModel(interruptions=port)
    ask = Asker(model)
    port.during = lambda: port.calls.append(("shown", model.active))
    await ask("start", reason="remote")
    await ask("start")  # already shown: nothing more to take
    assert port.calls == [TAKE, ("shown", False)] and model.get_state()["sound"] == "busy"
    assert model.active and [event for event, _ in model.journal] == ["surface"]
    await ask("stop")
    await ask("stop")
    assert port.calls[2:] == [("end", "i1")] and model.get_state()["sound"] is None


async def test_a_lock_while_taking_gives_the_sound_back():
    port = Port()
    model = AmbientModel(interruptions=port)
    port.during = lambda: model.set_locked(True)
    assert await Asker(model)("start") == "locked"
    assert not model.active and port.calls == [TAKE, ("end", "i1")] and model.journal == []


async def test_a_late_reply_is_refused_as_soon_as_the_session_is_over():
    offers = []

    class Silent(Port):
        async def take(self, owner, reason, wanted, adopt):
            offers.append(adopt)

    model = AmbientModel(interruptions=Silent())
    await Asker(model)("start")
    model.set_locked(True)  # and `settle` has not run
    assert offers[0]("late") is False and model.hold is None


async def test_a_lock_gives_the_sound_back():
    port = Port()
    model = AmbientModel(interruptions=port)
    await Asker(model)("start")
    model.set_locked(True)
    await model.settle()
    assert port.calls == [TAKE, ("end", "i1")]


@pytest.mark.parametrize("gives", ["taken", None])
async def test_a_stop_while_taking_is_carried_out(gives):
    port = GatedPort(gives)
    model = AmbientModel(interruptions=port)
    ask = Asker(model)
    assert await port.during_take(ask("start"), ask("stop")) == ({}, {})
    await model.settle()
    assert port.calls == ["take"] + (["end taken"] if gives else [])
    assert model.state == "idle" and model.journal == [] and model.hold is None
    port.calls.clear()
    assert await ask("start") == {} and model.state != "idle" and port.calls == ["take"]


async def test_other_commands_are_busy_while_taking():
    port = GatedPort()
    ask = Asker(AmbientModel(interruptions=port))
    assert (await port.during_take(ask("start"), ask("start")))[1] == "busy"


async def test_a_reset_while_taking_gives_the_sound_back():
    port = GatedPort()
    model = AmbientModel(interruptions=port)

    async def reset():
        model.reset()

    await port.during_take(Asker(model)("start"), reset())
    assert model.state == "idle" and port.calls == ["take", "end taken"]
