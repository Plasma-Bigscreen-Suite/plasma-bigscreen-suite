import json
from types import MappingProxyType

import pytest

from bigscreen_contract.fakes.model import ComponentModel, Refusal, envelope
from bigscreen_contract.spec import Arg, Command, ComponentSpec

TINY = ComponentSpec(
    key="tiny",
    bus_name="org.bigscreen.Tiny",
    path="/org/bigscreen/Tiny",
    states=("idle", "on"),
    quiet_state="idle",
    commands=MappingProxyType(
        {
            "set": Command("set", args=(Arg("value", "number", required=True, minimum=0, maximum=9),)),
            "boom": Command("boom"),
            "get_state": Command("get_state"),
        }
    ),
    state_keys=MappingProxyType({"value": lambda v: True}),
)


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class Tiny(ComponentModel):
    def __init__(self, **kw):
        self.value = 0
        self.calls = 0
        super().__init__(TINY, **kw)

    def natural_state(self):
        return "on" if self.value else "idle"

    def extra_state(self):
        return {"value": self.value}

    async def handle(self, command, arguments):
        self.calls += 1
        if command == "boom":
            raise RuntimeError("secret token abc")
        self.value = arguments["value"]
        return {"value": self.value}


@pytest.fixture
def model():
    m = Tiny(clock=Clock())
    m.changes = []
    m.on_change = lambda: m.changes.append(m.get_state()["value"])
    return m


async def ask(model, request):
    text = request if isinstance(request, str) else json.dumps(request)
    return json.loads(await model.execute(text))


MALFORMED = ["", "not json", "[]", '"x"', "1", "null", "NaN", '{"id": "a", "command": "get_state", "x": NaN}']


@pytest.mark.parametrize("text", MALFORMED)
async def test_malformed_requests_are_invalid_with_an_empty_id(model, text):
    reply = await ask(model, text)
    assert reply == {
        "id": "",
        "ok": False,
        "error": {"code": "invalid_request", "message": reply["error"]["message"]},
    }


async def test_deep_nesting_is_refused_not_crashed(model):
    text = '{"id": "a", "command": "get_state", "x": ' + "[" * 100000 + "]" * 100000 + "}"
    reply = await ask(model, text)
    assert reply["error"]["code"] == "invalid_request"


@pytest.mark.parametrize("bad", [None, "", "x" * 129, 5, [], True])
async def test_id_rules(model, bad):
    request = {"command": "get_state"} if bad is None else {"id": bad, "command": "get_state"}
    reply = await ask(model, request)
    assert reply["id"] == "" and reply["error"]["code"] == "invalid_request"


@pytest.mark.parametrize("good", ["x", "x" * 128, "é-ü-✓"])
async def test_good_ids_are_echoed(model, good):
    reply = await ask(model, {"id": good, "command": "get_state"})
    assert reply["id"] == good and reply["ok"] is True


async def test_command_rules(model):
    assert (await ask(model, {"id": "a"}))["error"]["code"] == "invalid_request"
    assert (await ask(model, {"id": "b", "command": 5}))["error"]["code"] == "invalid_request"
    reply = await ask(model, {"id": "c", "command": "fly"})
    assert reply["id"] == "c" and reply["error"]["code"] == "unsupported"


async def test_arguments_are_validated_without_coercion(model):
    for i, bad in enumerate([{"value": "5"}, {"value": 10}, {"value": True}, {}, {"value": 1, "zz": 1}]):
        reply = await ask(model, {"id": f"r{i}", "command": "set", **bad})
        assert reply["error"]["code"] == "invalid_request", bad
    assert model.calls == 0 and model.changes == []


async def test_size_limit_counts_utf8_bytes(model):
    base = json.dumps({"id": "s", "command": "get_state"})
    exact = base[:-1] + " " * (16384 - len(base)) + "}"
    assert len(exact.encode()) == 16384
    assert (await ask(model, exact))["ok"] is True
    over = base[:-1] + " " * (16385 - len(base)) + "}"
    reply = await ask(model, over)
    assert reply["id"] == "" and reply["error"]["code"] == "invalid_request"
    wide = json.dumps({"id": "w", "command": "get_state", "pad": "é" * 8190}, ensure_ascii=False)
    assert len(wide) < 16384 < len(wide.encode())
    assert (await ask(model, wide))["id"] == ""


async def test_repeated_id_returns_the_first_reply_and_runs_once(model):
    first = await model.execute('{"id": "same", "command": "set", "value": 3}')
    await ask(model, {"id": "other", "command": "set", "value": 4})
    again = await model.execute('{"id": "same", "command": "set", "value": 3}')
    assert again == first and model.calls == 2 and model.value == 4
    assert model.changes == [3, 4]


async def test_the_129th_id_evicts_the_oldest(model):
    await ask(model, {"id": "first", "command": "set", "value": 1})
    for i in range(128):
        await ask(model, {"id": f"g{i}", "command": "get_state"})
    await ask(model, {"id": "first", "command": "set", "value": 1})
    assert model.calls == 2


async def test_get_state_base_keys_and_capabilities(model):
    state = (await ask(model, {"id": "a", "command": "get_state"}))["result"]
    assert state == {
        "protocol": 1,
        "component": "tiny",
        "version": "0.0.0+fake",
        "ready": True,
        "state": "idle",
        "capabilities": ["set", "boom", "get_state"],
        "value": 0,
    }


async def test_on_change_fires_once_per_change_and_not_for_rejections(model):
    await ask(model, {"id": "1", "command": "set", "value": 2})
    await ask(model, {"id": "2", "command": "set", "value": 2})
    await ask(model, {"id": "3", "command": "set", "value": 99})
    await ask(model, {"id": "4", "command": "get_state"})
    assert model.changes == [2]


async def test_fail_next(model):
    model.fail_next("set", "busy")
    assert (await ask(model, {"id": "1", "command": "set", "value": 2}))["error"]["code"] == "busy"
    assert (await ask(model, {"id": "2", "command": "set", "value": 2}))["ok"] is True
    with pytest.raises(ValueError):
        model.fail_next("set", "nope")


async def test_internal_errors_do_not_leak_the_exception_text(model):
    reply = await ask(model, {"id": "1", "command": "boom"})
    assert reply["error"]["code"] == "internal" and "secret" not in reply["error"]["message"]


async def test_concurrent_mutating_command_is_busy(model):
    model._running = "set"
    assert (await ask(model, {"id": "1", "command": "set", "value": 1}))["error"]["code"] == "busy"
    assert (await ask(model, {"id": "2", "command": "get_state"}))["ok"] is True


async def test_unimplemented_command_is_unsupported():
    model = ComponentModel(TINY)
    assert (await ask(model, {"id": "1", "command": "boom"}))["error"]["code"] == "unsupported"


def test_lock_and_forced_state(model):
    seen = []
    model.on_lock = lambda: seen.append("lock")
    model.set_locked(True)
    model.set_locked(True)
    assert model.locked and seen == ["lock"]
    model.force_state("on")
    assert model.state == "on" and model.get_state()["state"] == "on"
    with pytest.raises(ValueError):
        model.force_state("zz")
    model.reset()
    assert model.state == "idle"


def test_timers(model):
    fired = []
    model.schedule(5, lambda: fired.append("a"))
    gone = model.schedule(1, lambda: fired.append("b"))
    model.cancel(gone)
    assert model.next_deadline() == 105
    model.clock.now = 104
    model.advance()
    assert fired == []
    model.clock.now = 105
    model.advance()
    assert fired == ["a"] and model.next_deadline() is None


def test_refusal_and_envelope():
    with pytest.raises(ValueError):
        Refusal("nope", "x")
    assert json.loads(envelope("i")) == {"id": "i", "ok": True, "result": {}}
