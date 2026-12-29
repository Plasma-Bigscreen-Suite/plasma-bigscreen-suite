"""Section 1 of docs/contracts.md, for any component."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from typing import Any

from dbus_next import MessageType, Variant

from .. import spec
from ..client import Reply, Target
from ..launch import name_owner
from ..registry import QUIET_WINDOW, SIGNAL_WINDOW, ContractViolation, Skipped, check, expect, register

# --- helpers shared by the component checks ----------------------------------------------------


def fresh_id() -> str:
    return str(uuid.uuid4())


def expect_code(reply: Reply, code: str, what: str) -> None:
    expect(
        not reply.ok and reply.code == code,
        f"{what}: expected {code}, got " + ("ok" if reply.ok else f"{reply.code} ({reply.message})"),
    )


def expect_ok(reply: Reply, what: str) -> dict[str, Any]:
    expect(reply.ok, f"{what}: expected ok, got {reply.code} ({reply.message})")
    return reply.result  # type: ignore[return-value]


def with_trusted(target: Target, value: Any) -> Any:
    """`value` with example URLs moved to the trusted origin; Skipped when there is none."""
    if not spec.contains_url(value):
        return value
    if target.trusted_origin is None:
        raise Skipped("this probe needs a trusted URL: pass --trusted-origin")
    return spec.with_origin(value, target.trusted_origin)


async def quiet(target: Target) -> None:
    """Let signals in flight arrive (a get_state round trip), then clear the log."""
    await asyncio.sleep(0.1)
    await target.state()
    target.signals.clear()


# Per component: a request that changes get_state, a second one that changes it differently, and
# the get_state key they change. Built from one get_state read.
async def two_changes(target: Target) -> tuple[dict[str, Any], dict[str, Any], str, Any]:
    """(first request, second request, key, original value of key)."""
    state = await target.state()
    key = target.spec.key
    if key == "glance":
        show = {"command": "show", "duration": 0, "content": {"type": "notification", "title": "Check"}}
        return show, {"command": "dismiss", "all": True}, "active", state["active"]
    if key == "ambient":
        first, second = [v for v in (1234, 1235, 1236) if v != state["interval"]][:2]
        configure = {"command": "configure"}
        return (
            {**configure, "interval": first},
            {**configure, "interval": second},
            "interval",
            state["interval"],
        )
    muted = state["microphone"]["muted"]
    return (
        {"command": "set_muted", "muted": not muted},
        {"command": "set_muted", "muted": muted},
        "microphone",
        state["microphone"],
    )


async def undo(target: Target, key: str, original: Any) -> None:
    if key == "interval":
        await target.call("configure", interval=original)
    elif key == "microphone":
        await target.call("set_muted", muted=original["muted"])


async def state_changing(target: Target) -> str:
    """Make State leave the quiet state; the command used, or Skipped."""
    commands = {"glance": ("show", {"content": {"type": "notification", "title": "State"}, "duration": 0})}
    commands["ambient"] = ("start", {})
    commands["assist"] = ("activate", {"source": "cli"})
    command, arguments = commands[target.spec.key]
    reply = await target.call(command, **arguments)
    if not reply.ok and reply.code == "unavailable":
        raise Skipped(f"{command} answered unavailable, so State cannot be changed from outside")
    expect_ok(reply, command)
    return command


# --- c1.* ---------------------------------------------------------------------------------------


@check("c1.introspection", "1")
async def introspection(target: Target) -> None:
    """The contract interface: Execute(s)->s, StateChanged(), Protocol u, Version s, State s."""
    node = await target.introspection()
    found = [i for i in node.interfaces if i.name == target.spec.interface]
    expect(found, f"no interface {target.spec.interface} at {target.spec.path}")
    interface = found[0]
    execute = [m for m in interface.methods if m.name == "Execute"]
    expect(execute, "no Execute method")
    expect(
        [a.signature for a in execute[0].in_args] == ["s"]
        and [a.signature for a in execute[0].out_args] == ["s"],
        "Execute must take one string and return one string",
    )
    signals = [s for s in interface.signals if s.name == "StateChanged"]
    expect(signals and not signals[0].args, "StateChanged must exist and carry no arguments")
    properties = {p.name: p for p in interface.properties}
    for name, signature in (("Protocol", "u"), ("Version", "s"), ("State", "s")):
        expect(name in properties, f"no property {name}")
        expect(properties[name].signature == signature, f"{name} must have the signature {signature}")
        expect(properties[name].access.value == "read", f"{name} must be read-only")


@check("c1.properties", "1")
async def properties(target: Target) -> None:
    """Protocol is 1, Version and State match get_state, and none of them can be set."""
    state = await target.state()
    expect(await target.prop("Protocol") == 1, "Protocol must be 1")
    version = await target.prop("Version")
    expect(isinstance(version, str) and version, "Version must be a non-empty string")
    expect(
        version == state.get("version"),
        f"Version {version!r} differs from get_state {state.get('version')!r}",
    )
    current = await target.prop("State")
    expect(current in target.spec.states, f"State {current!r} is not a state of {target.spec.key}")
    expect(current == state.get("state"), "the State property differs from get_state.state")
    for name, value in (
        ("Protocol", Variant("u", 2)),
        ("Version", Variant("s", "9.9.9")),
        ("State", Variant("s", "x")),
    ):
        reply = await target.dbus(
            "org.freedesktop.DBus.Properties", "Set", "ssv", [target.spec.interface, name, value]
        )
        expect(reply.message_type == MessageType.ERROR, f"setting {name} must be refused")
    expect(await target.prop("Version") == version, "Version changed after a refused Set")


def _nested(depth: int) -> str:
    return '{"id": "deep", "command": "get_state", "nested": ' + '{"a": ' * depth + "1" + "}" * depth + "}"


@check("c1.malformed", "1")
async def malformed(target: Target) -> None:
    """Text that is not a JSON object is invalid_request with the id ""; the service survives."""
    for text in ("", "not json", "[]", '"x"', "1", "null", "{", '{"id": "x", "command": "get_state"', "{}"):
        reply = await target.send_text(text)
        expect_code(reply, "invalid_request", f"the request {text!r}")
        expect(reply.id == "", f'the reply to {text!r} must have the id "", not {reply.id!r}')
    reply = await target.send_text(_nested(200))
    expect_code(reply, "invalid_request", "an unknown argument nested 200 deep")
    expect(reply.id in ("", "deep"), "the reply to a deeply nested request has a wrong id")
    await target.state()


@check("c1.id-rules", "1")
async def id_rules(target: Target) -> None:
    """Ids are strings of 1..128 characters, echoed unchanged; anything else gets the id ""."""
    for bad in (None, "", "x" * 129, 5, [], {}, True):
        request: dict[str, Any] = {"command": "get_state"}
        if bad is not None:
            request["id"] = bad
        reply = await target.send(request)
        expect_code(reply, "invalid_request", f"the id {bad!r}")
        expect(reply.id == "", f'the reply to the id {bad!r} must have the id ""')
    request = {"id": None, "command": "get_state"}
    reply = await target.send(request)
    expect_code(reply, "invalid_request", "the id null")
    longest = fresh_id().replace("-", "")[:8] + "y" * 120
    for good in ("x", longest, "é-ü-✓-" + fresh_id()):
        reply = await target.send({"id": good, "command": "get_state"})
        expect(
            reply.ok and reply.id == good, f"the id {good[:20]!r}... ({len(good)} characters) must be echoed"
        )


@check("c1.command-rules", "1")
async def command_rules(target: Target) -> None:
    """A missing or non-string command is invalid_request; an unknown one is unsupported."""
    for request in ({}, {"command": 5}, {"command": None}, {"command": ["get_state"]}):
        request_id = fresh_id()
        reply = await target.send({"id": request_id, **request})
        expect_code(reply, "invalid_request", f"the command {request.get('command', '(missing)')!r}")
        expect(reply.id == request_id, "a request with a usable id must have it echoed")
    reply = await target.call("zz_unknown_command")
    expect_code(reply, "unsupported", "an unknown command")


@check("c1.unknown-argument", "1")
async def unknown_argument(target: Target) -> None:
    """Every command with one unknown argument is invalid_request and changes nothing."""
    before = await target.state()
    for name, command in target.spec.commands.items():
        arguments = with_trusted(target, dict(command.example))
        reply = await target.call(name, **arguments, zz_unknown=1)
        expect_code(reply, "invalid_request", f"{name} with the unknown argument zz_unknown")
    after = await target.state()
    expect(after == before, "a rejected request changed get_state")


def _padded(request_id: str, size: int) -> str:
    base = json.dumps({"id": request_id, "command": "get_state"})
    return base[:-1] + " " * (size - len(base.encode())) + "}"


@check("c1.oversize", "1")
async def oversize(target: Target) -> None:
    """16384 UTF-8 bytes are accepted; one more, or 1 MiB, is invalid_request with the id ""."""
    request_id = fresh_id()
    reply = await target.send_text(_padded(request_id, spec.MAX_REQUEST_BYTES))
    expect(reply.ok and reply.id == request_id, "a request of exactly 16384 bytes must be accepted")
    reply = await target.send_text(_padded(fresh_id(), spec.MAX_REQUEST_BYTES + 1))
    expect_code(reply, "invalid_request", "a request of 16385 bytes")
    expect(reply.id == "", 'the reply to an oversize request has the id ""')
    wide = json.dumps({"id": fresh_id(), "command": "get_state", "p": "é" * 8000}, ensure_ascii=False)
    reply = await target.send_text(wide)  # 8000 characters, 16000+ bytes: counted in bytes
    expect_code(reply, "invalid_request", "a request over 16 KiB in UTF-8 bytes but not in characters")
    started = time.monotonic()
    reply = await target.send_text(_padded(fresh_id(), 1024 * 1024))
    expect_code(reply, "invalid_request", "a request of 1 MiB")
    expect(time.monotonic() - started < 2.0, "a 1 MiB request must be refused within 2 s")


@check("c1.idempotent", "1")
async def idempotent(target: Target) -> None:
    """A repeated id returns the first reply and does nothing again."""
    first_request, second_request, key, original = await two_changes(target)
    text = json.dumps({"id": fresh_id(), **first_request})
    first = await target.send_text(text)
    expect_ok(first, "the first request")
    again = await target.send_text(text)
    expect(again.raw == first.raw, "a repeated id must return exactly the first reply")
    expect_ok(await target.send({"id": fresh_id(), **second_request}), "the second request")
    expected = (await target.state())[key]
    # 127 ids since the first (the second request, the get_state above and 125 more): it must be
    # remembered whether or not get_state replies are.
    for _ in range(spec.REMEMBERED_REPLIES - 3):
        await target.call("get_state")
    late = await target.send_text(text)
    expect(late.raw == first.raw, "the first reply must still be returned 127 requests later")
    expect((await target.state())[key] == expected, "a repeated id ran the command again")
    await undo(target, key, original)


@check("c1.get-state", "1")
async def get_state(target: Target) -> None:
    """get_state has the base keys and the component's keys, matches State and never blocks."""
    state = await target.state()
    expect(state.get("protocol") == 1, "protocol must be 1")
    expect(state.get("component") == target.spec.key, f"component must be {target.spec.key!r}")
    expect(isinstance(state.get("version"), str) and state["version"], "version must be a non-empty string")
    expect(isinstance(state.get("ready"), bool), "ready must be a boolean")
    expect(state.get("state") in target.spec.states, f"state {state.get('state')!r} is not a known state")
    expect(state["state"] == await target.prop("State"), "state must equal the State property")
    capabilities = state.get("capabilities")
    expect(
        isinstance(capabilities, list) and all(isinstance(c, str) for c in capabilities),
        "capabilities must be a list of command names",
    )
    expect(len(set(capabilities)) == len(capabilities), "capabilities has a name twice")
    for key, predicate in target.spec.state_keys.items():
        expect(key in state, f"get_state lacks {key!r}")
        expect(predicate(state[key]), f"get_state {key!r} has the wrong shape: {state[key]!r}")
    for _ in range(50):
        reply = await target.call("get_state")
        expect(reply.ok and reply.seconds < 1.0, "get_state must answer at once, every time")


@check("c1.state-property", "1")
async def state_property(target: Target) -> None:
    """A change of State is announced with PropertiesChanged and the property equals get_state."""
    await quiet(target)
    command = await state_changing(target)
    await target.wait_for(
        lambda: target.signals.state_updates(target.spec.interface),
        SIGNAL_WINDOW,
        f"no PropertiesChanged naming State within {SIGNAL_WINDOW:g} s after {command}",
    )

    async def compared() -> dict[str, Any] | None:
        """A get_state that was compared: one between two equal reads of State, since the state may go
        on by itself meanwhile."""
        before, state, after = await target.prop("State"), await target.state(), await target.prop("State")
        expect(before != after or state["state"] == before, "State differs from get_state.state")
        return state if before == after else None

    state = await target.wait_for(compared, SIGNAL_WINDOW, "State never stayed the same around a get_state")
    expect(state["state"] != target.spec.quiet_state, f"{command} did not change State")


@check("c1.state-changed", "1")
async def state_changed(target: Target) -> None:
    """StateChanged follows a real change, and only a real change."""
    request, _, key, original = await two_changes(target)
    await quiet(target)
    request_id = fresh_id()
    expect_ok(await target.send({"id": request_id, **request}), "the change")
    await target.wait_for(
        lambda: target.signals.state_changed, SIGNAL_WINDOW, f"no StateChanged within {SIGNAL_WINDOW:g} s"
    )
    await quiet(target)
    deadline = time.monotonic() + QUIET_WINDOW
    await target.send({"id": request_id, **request})
    await target.call("zz_unknown_command")
    await target.call("get_state", zz_unknown=1)
    while time.monotonic() < deadline:
        await target.call("get_state")
        await asyncio.sleep(0.05)
    expect(
        not target.signals.state_changed,
        "StateChanged was emitted without a change (get_state calls, a repeated id or a rejected request)",
    )
    await undo(target, key, original)


@check("c1.capabilities", "1")
async def capabilities(target: Target) -> None:
    """Every command named in capabilities is accepted with valid arguments."""
    names = (await target.state())["capabilities"]
    unknown = [n for n in names if n not in target.spec.commands]
    if unknown:
        target.note(f"capabilities the contract does not define: {', '.join(unknown)}")
    for name in names:
        command = target.spec.commands.get(name)
        if command is None:
            continue
        reply = await target.call(name, **with_trusted(target, dict(command.example)))
        expect(
            reply.ok or reply.code not in ("unsupported", "invalid_request"),
            f"{name} is in capabilities but its valid example answered {reply.code} ({reply.message})",
        )
        await target.reset()


@check("c1.single-instance", "1", needs=["launch"])
async def single_instance(target: Target) -> None:
    """A second instance leaves the name with the first, which keeps answering."""
    owner = target.owner

    async def unchanged() -> None:
        current = await name_owner(target.bus, target.bus_name)
        expect(current == owner, "a second instance took the bus name from the first")

    status = await target.launcher.start_second(watch=unchanged)
    target.note(
        "the second instance " + ("kept running (killed after 5 s)" if status == -1 else f"exited {status}")
    )
    await unchanged()
    await target.state()


# --- c1.arguments.<command>: generated from spec.py ---------------------------------------------


def _probes(command: spec.Command) -> list[tuple[str, dict[str, Any]]]:
    probes: list[tuple[str, dict[str, Any]]] = []
    base = dict(command.example)
    for arg in command.args:
        for bad in spec.invalid_values(arg):
            probes.append((f"{arg.name}={json.dumps(bad, ensure_ascii=False)[:80]}", {**base, arg.name: bad}))
        if arg.required:
            probes.append((f"without {arg.name}", {k: v for k, v in base.items() if k != arg.name}))
    return probes


def _argument_check(name: str):
    async def run(target: Target) -> None:
        command = target.spec.commands[name]
        skipped = 0
        for label, arguments in _probes(command):
            try:
                arguments = with_trusted(target, arguments)
            except Skipped:
                skipped += 1
                continue
            reply = await target.call(name, **arguments)
            if reply.ok:
                await target.reset()
            expect_code(reply, "invalid_request", f"{name} with {label}")
        for arg in command.args:
            for value in spec.boundary_values(arg):  # no command takes a URL at the top level
                arguments = {**command.example, arg.name: value}
                reply = await target.call(name, **arguments)
                expect(
                    reply.ok or reply.code != "invalid_request",
                    f"{name} with {arg.name} at its bound ({json.dumps(value)[:40]}) is valid by section 1, "
                    f"but was refused: {reply.message}",
                )
                await target.reset()
        reply = await target.call(name, **command.example)
        if reply.ok:
            missing = [k for k in command.result_keys if k not in reply.result]  # type: ignore[operator]
            expect(not missing, f"the result of {name} lacks {', '.join(missing)}")
        else:
            expect(
                reply.code in command.example_errors,
                f"{name} with valid arguments answered {reply.code} ({reply.message})",
            )
        if skipped:
            target.note(f"{skipped} probes need a trusted URL and were not sent: pass --trusted-origin")

    run.__doc__ = f"Every invalid argument of {name} is refused, valid ones are accepted."
    return run


def _register_argument_checks() -> None:
    names: dict[str, set[str]] = {}
    for component in spec.SPECS.values():
        for name in component.commands:
            names.setdefault(name, set()).add(component.key)
    sections = {"glance": "2", "ambient": "3", "assist": "4"}
    for name, components in names.items():
        section = "1" if len(components) > 1 else sections[next(iter(components))]
        register(f"c1.arguments.{name}", section, _argument_check(name), components)


_register_argument_checks()

__all__ = ["ContractViolation", "expect_code", "expect_ok", "quiet", "state_changing", "two_changes"]
