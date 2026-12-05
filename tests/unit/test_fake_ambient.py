import pytest

from bigscreen_contract import spec
from bigscreen_contract.fakes.ambient import AmbientModel

from .helpers import Asker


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
