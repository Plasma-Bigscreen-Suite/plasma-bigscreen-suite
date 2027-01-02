"""Section 4, "Input from Couchloom Cast": the tables, the frames and the fake's turn."""

import json

import pytest

from bigscreen_contract import assist_input as contract
from bigscreen_contract.fakes.assist import AssistModel
from bigscreen_contract.fakes.assist_input import ANSWER, ANSWER_AFTER, HEARD
from bigscreen_contract.fakes.model import Refusal

from .helpers import Asker, GatedPort
from .test_spec import CONTRACTS

SECTION = CONTRACTS.split("### Input from Couchloom Cast")[1].split("\n## ")[0]
AUDIO = {"input": "audio", "mode": "hold", "destination": "tv", "conversation_id": None, "label": "Phone"}
TEXT = {"input": "text", "text": "hello", "destination": "silent", "conversation_id": "c1", "label": "Phone"}


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


class Cast:
    """What Couchloom Cast sees of one turn."""

    def __init__(self, model, request):
        self.sent = []
        self.closed = 0
        self.result = model.open_remote(request, self.sent.append, self._close)

    def _close(self):
        self.closed += 1


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def assist(clock):
    return AssistModel(clock=clock)


def test_the_contract_text_names_everything_in_the_tables():
    for keys in (contract.REMOTE_INPUT, contract.EVENTS, contract.INPUTS, *contract.EVENTS.values()):
        for key in keys:
            assert f"`{key}`" in SECTION or f'"{key}"' in SECTION, key
    for fields in contract.INPUTS.values():
        for arg in fields:
            assert f"| `{arg.name}` |" in SECTION, arg.name
    assert str(contract.MAX_AUDIO) in SECTION and str(contract.MAX_JSON) in SECTION
    for number in (contract.AUDIO, contract.JSON):
        assert f"`0x{number:02x}`" in SECTION


def test_the_contracts_example_is_a_valid_state_and_request():
    blocks = SECTION.split("```json\n")[1:]
    state, request = (block.split("```")[0] for block in blocks[:2])
    assert contract.remote_input_problem(json.loads("{" + state + "}")["remote_input"]) is None
    body = json.loads(request)
    assert body.pop("id") and contract.open_problem(body) is None


def test_open_problem():
    assert contract.open_problem(AUDIO) is None and contract.open_problem(TEXT) is None
    for bad in (
        {**TEXT, "text": "  "},
        {**TEXT, "text": "a\nb"},
        {**AUDIO, "label": " "},
        {},
        {**AUDIO, "input": ["audio"]},
        {**AUDIO, "text": "x"},
        {**TEXT, "text": "a" * 501},
    ):
        assert contract.open_problem(bad), bad


def test_remote_input_problem(assist):
    assert contract.remote_input_problem(assist.remote_input()) is None
    assert contract.remote_input_problem({**assist.remote_input(), "listen_timeout": 7.5}) is None
    assert "'reply_window'" in contract.remote_input_problem({**assist.remote_input(), "reply_window": "30"})
    assert contract.remote_input_problem([]) == "is not an object"
    assert "lacks 'busy'" in contract.remote_input_problem({"protocol": 1, "audio": True, "text": True})
    assert "'max_hold'" in contract.remote_input_problem({**assist.remote_input(), "max_hold": -1})
    assert "destinations" in contract.remote_input_problem({**assist.remote_input(), "destinations": "tv"})


@pytest.mark.parametrize(
    ("value", "problem"),
    [
        ({"type": "state", "state": "processing"}, None),
        ({"type": "cancelled", "reason": "tv"}, None),
        ({"type": "error", "code": "timeout", "reason": "no_speech", "message": "x", "sent": False}, None),
        ({"type": "error", "code": "zz", "reason": "no_speech", "message": "x", "sent": False}, "'code'"),
        ({"type": "result"}, "result lacks"),
        ({"type": "zz"}, "unknown object"),
        ([], "unknown object"),
    ],
)
def test_event_problem(value, problem):
    found = contract.event_problem(value)
    assert found is None if problem is None else problem in found


def test_frames_split_anywhere():
    data = contract.json_frame({"type": "end", "n": "é"}) + contract.frame(contract.AUDIO, b"abcd")
    expected = [(contract.JSON, {"type": "end", "n": "é"}), (contract.AUDIO, b"abcd")]
    assert contract.Frames().feed(data) == expected
    frames, seen = contract.Frames(), []
    for index in range(len(data)):
        seen += frames.feed(data[index : index + 1])
    assert seen == expected


@pytest.mark.parametrize(
    "data",
    [
        contract.frame(0x03, b""),
        contract.frame(contract.AUDIO, b"abc"),
        contract.frame(contract.AUDIO, bytes(3202)),
        contract.frame(contract.JSON, bytes(32769))[:3],
        contract.frame(contract.JSON, b"{"),
        contract.frame(contract.JSON, b"[]"),
    ],
)
def test_bad_frames(data):
    with pytest.raises(contract.BadFrame):
        contract.Frames().feed(data)


def test_a_spoken_turn_on_the_television(assist, clock):
    cast = Cast(assist, AUDIO)
    assert cast.result == {"state": "listening"}
    assert (assist.state, assist.origin, assist.remote_input()["busy"]) == ("listening", "Phone", True)
    assist.remote_frame(contract.AUDIO, bytes(640))
    assert assist.remote.received == 640
    assist.remote_frame(contract.JSON, {"type": "end"})
    assist.remote_frame(contract.AUDIO, bytes(640))  # on its way when the speech ended
    assist.remote_frame(contract.JSON, {"type": "end"})
    assert assist.remote.received == 640 and assist.state == "processing"
    assist.remote_closed()  # after the end the turn goes on
    clock.now = ANSWER_AFTER
    assist.advance()
    assert [value["type"] for value in cast.sent] == ["state", "transcript", "result"]
    last = cast.sent[-1]
    assert (last["transcript"], last["response"], last["spoken"]) == (HEARD, ANSWER, "tv")
    assert last["conversation_id"] == "fake-conversation" and cast.closed == 1
    assert (assist.state, assist.origin, assist.last_outcome) == ("idle", "", "done")
    assert all(contract.event_problem(value) is None for value in cast.sent)
    assist.remote_frame(contract.JSON, {"type": "cancel"})  # too late: nothing happens
    assert cast.closed == 1


def test_an_object_assist_does_not_know(assist):
    Cast(assist, AUDIO)
    with pytest.raises(contract.BadFrame):
        assist.remote_frame(contract.JSON, {"type": "zz"})


def test_a_silent_typed_turn(assist, clock):
    cast = Cast(assist, TEXT)
    assert cast.result == {"state": "processing"}
    assert (assist.state, assist.origin, assist.remote_input()["busy"]) == ("idle", "", True)
    clock.now = ANSWER_AFTER
    assist.advance()
    assert len(cast.sent) == 1
    assert (cast.sent[0]["spoken"], cast.sent[0]["conversation_id"]) == ("none", "c1")
    assert assist.last_outcome is None


def test_how_a_turn_is_cancelled(assist, clock):
    cast = Cast(assist, AUDIO)
    assist.remote_frame(contract.JSON, {"type": "end"})
    assist.remote_frame(contract.JSON, {"type": "cancel"})
    assert cast.sent[-1] == {"type": "cancelled", "reason": "caller"}
    clock.now = 1
    assist.advance()  # its answer never comes
    assert cast.closed == 1 and assist.last_outcome == "cancelled"
    for end, reason in (
        (lambda: assist.remote_closed(), "caller"),
        (lambda: assist.set_locked(True), "locked"),
        (lambda: assist.reset(), "shutdown"),
    ):
        cast = Cast(assist, AUDIO)
        end()
        assert cast.sent[-1] == {"type": "cancelled", "reason": reason} and assist.state == "idle"


async def test_the_television_during_a_phones_turn(assist):
    ask = Asker(assist)
    cast = Cast(assist, {**AUDIO, "destination": "silent"})
    assert await ask("activate") == {} and assist.state == "idle"  # nothing starts while a turn runs
    assert await ask("cancel") == {}
    assert cast.sent == [{"type": "cancelled", "reason": "tv"}]


def refusal(assist, request, trusted=True):
    with pytest.raises(Refusal) as refused:
        assist.check_open(request, trusted)
    return refused.value.code


async def test_refusals_in_the_order_of_the_contract():
    assist = AssistModel(microphone=False)
    assist.check_open(TEXT, True)  # the television needs no microphone
    Cast(assist, AUDIO)
    assert refusal(assist, TEXT) == "busy"
    assist.locked = True
    assert refusal(assist, TEXT) == "locked"
    assert refusal(assist, TEXT, trusted=False) == "untrusted"
    assert refusal(assist, {}, trusted=False) == "invalid_request"
    assert refusal(AssistModel(home_assistant=False), TEXT) == "unavailable"


@pytest.mark.parametrize("request_", [AUDIO, TEXT, {**AUDIO, "destination": "silent"}])
async def test_a_phones_turn_never_asks_for_the_sound(clock, request_):
    """Section 5, "Who takes the sound": not at its start, nor by the television's button during it."""
    port = GatedPort()
    port.answer.set()
    assist = AssistModel(clock=clock, interruptions=port)
    cast = Cast(assist, request_)
    assert await Asker(assist)("activate") == {}
    assist.remote_frame(contract.JSON, {"type": "end"})
    clock.now += ANSWER_AFTER
    assist.advance()
    await assist.settle()
    assert cast.sent[-1]["type"] == "result" and port.calls == []


async def test_a_phones_turn_outlives_the_take_of_a_cancelled_one():
    """The bridge answers the television's turn only after the phone's has begun."""
    port = GatedPort()
    assist = AssistModel(interruptions=port)
    ask = Asker(assist)
    turns = []

    async def replaced():
        assert await ask("cancel") == {}
        turns.append(Cast(assist, AUDIO))

    await port.during_take(ask("activate"), replaced())
    assert assist.state == "listening" and assist.origin == "Phone" and turns[0].sent == []
    assert port.calls == ["take", "end taken"]


async def test_a_cancel_ends_only_the_turn_it_was_meant_for():
    """The phone's turn begins while the television's gives the sound back."""
    port = GatedPort()
    port.answer.set()
    assist = AssistModel(interruptions=port)
    ask = Asker(assist)
    await ask("activate")
    turns = []

    async def end(_interruption):
        turns.append(Cast(assist, AUDIO))

    port.end = end
    assert await ask("cancel") == {}
    assert assist.state == "listening" and turns[0].sent == []
