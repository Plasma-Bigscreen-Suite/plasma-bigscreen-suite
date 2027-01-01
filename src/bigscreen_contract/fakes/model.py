"""The reference model of section 1: request validation, ids, replies and state changes.

A model has no I/O: time comes from injected clocks and the D-Bus adapter (`service.py`) calls
`advance()` to run timers. Validation is generated from `spec.py`.
"""

from __future__ import annotations

import json
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from typing import Any, Protocol

from .. import spec
from ..spec import ComponentSpec


class Refusal(Exception):
    """A command refused with one of the error codes of section 1."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        if code not in spec.ERROR_CODES:
            raise ValueError(f"{code} is not an error code of the contract")
        self.code = code
        self.message = message


def envelope(request_id: str, result: dict | None = None, error: Refusal | None = None) -> str:
    if error is not None:
        body: dict[str, Any] = {
            "id": request_id,
            "ok": False,
            "error": {"code": error.code, "message": error.message},
        }
    else:
        body = {"id": request_id, "ok": True, "result": result if result is not None else {}}
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def _no_constants(name: str) -> None:
    raise ValueError(f"{name} is not JSON")


def parse_request(text: str, limit: int = spec.MAX_REQUEST_BYTES) -> tuple[str, dict[str, Any]]:
    """The id and the request object, or a Refusal whose reply id is `""`."""
    if len(text.encode("utf-8")) > limit:
        raise Refusal("invalid_request", "the request is larger than 16 KiB")
    try:
        request = json.loads(text, parse_constant=_no_constants)
    except (ValueError, RecursionError):
        raise Refusal("invalid_request", "the request is not JSON") from None
    if not isinstance(request, dict):
        raise Refusal("invalid_request", "the request is not a JSON object")
    request_id = request.get("id")
    if not isinstance(request_id, str) or not 1 <= len(request_id) <= spec.MAX_ID_LENGTH:
        raise Refusal("invalid_request", "id must be a string of 1 to 128 characters")
    return request_id, request


# Whether the request that is being carried out comes from a person: section 2 counts every D-Bus client
# but the bridge as one. The adapter sets it for each call; without a bus nobody is a person.
FROM_PERSON: ContextVar[bool] = ContextVar("from_person", default=False)


class InterruptionPort(Protocol):
    """The bridge's `Interruptions` interface (section 5); None from a call means no hold."""

    output: str  # after a take: "free", "busy" or "unknown" (section 5, "Taking the sound")

    # `wanted` says whether what asked is still active; `adopt` is offered the id of a late reply.
    def take(
        self, owner: str, reason: str, wanted: Callable[[], bool], adopt: Callable[[str], bool]
    ) -> Awaitable[str | None]: ...
    def guard(self, owner: str, reason: str) -> Awaitable[str | None]: ...
    def end(self, interruption: str) -> Awaitable[None]: ...
    def released(self) -> Awaitable[None]: ...  # what asked has ended
    def reconcile(self, owner: str) -> Awaitable[bool]: ...


class ComponentModel:
    """Section 1 for any component; subclasses implement `handle` and the extra state."""

    MAX_REQUEST_BYTES = spec.MAX_REQUEST_BYTES
    INTERRUPTS: frozenset[str] = frozenset()  # commands carried out while the bridge is asked
    FEATURES: tuple[str, ...] = ()  # get_state has `features` only when there are any

    # Subclasses set their own attributes before calling this __init__: it reads get_state().

    def __init__(
        self,
        component: ComponentSpec,
        *,
        version: str = "0.0.0+fake",
        clock: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
        interruptions: InterruptionPort | None = None,
    ) -> None:
        self.spec = component
        self.version = version
        self.clock = clock
        self.wall = wall
        self.interruptions = interruptions
        self.hold: str | None = None  # the id `take_sound` got
        self.pending_ends: list[str] = []
        self.asker: object | None = None  # stands for what took the sound, until it ends
        self.over = False  # it has ended, and `settle` has not told the port yet
        self.taking = False  # the bridge was asked for the sound and has not answered
        self.abandoned = False  # stopped while it was asked: map nothing, say nothing
        # What the bus does not show: ("surface" | "sound", time.monotonic()). For tests only.
        self.journal: list[tuple[str, float]] = []
        self.ready = True
        self.locked = False
        self.forced_state: str | None = None
        self.on_change: Callable[[], None] = lambda: None
        self._replies: OrderedDict[str, str] = OrderedDict()
        self._fail: dict[str, str] = {}
        self._timers: list[tuple[float, int, Callable[[], None]]] = []
        self._timer_ids = 0
        self._running: str | None = None
        self._last = self._snapshot()

    # --- what subclasses provide ---------------------------------------------------------------

    def natural_state(self) -> str:
        return self.spec.quiet_state

    def extra_state(self) -> dict[str, Any]:
        return {}

    async def handle(self, command: str, arguments: dict[str, Any]) -> dict[str, Any]:
        raise Refusal("unsupported", f"{command} is not implemented")

    async def settle(self) -> None:
        """Send the `End` calls owed, each id once; called after the focus has been given back and
        by the adapter after `advance`."""
        while self.pending_ends:
            interruption = self.pending_ends.pop(0)
            if self.interruptions is not None:
                await self.interruptions.end(interruption)
        if self.over and self.may_reconcile():
            self.over = False
            if self.interruptions is not None:
                await self.interruptions.released()

    def may_reconcile(self) -> bool:
        """Whether ending an older interruption now cannot resume the film under what is on screen."""
        return True

    def on_lock(self) -> None:
        """Called when the session becomes locked."""

    async def select(self, ref: str) -> bool:
        """A person presses Select on `ref` of a card (section 2); whether that was delivered."""
        raise ValueError(f"{self.spec.key} has no card with this ref")

    def reset(self) -> None:
        """Back to the quiet state (the Testing interface's Reset)."""
        self.forced_state = None
        self._fail.clear()
        self._timers.clear()
        self.journal.clear()
        self.abandon()
        self.give_back()
        self.changed()

    # --- taking the sound (section 5), for a component with one interruption at a time ---------

    async def take_sound(self, reason: str) -> None:
        """Ask for the sound output and wait for the answer; go on whatever it is."""
        self.abandoned = False
        if self.interruptions is not None:
            asker = self.asker = object()
            taking = self.interruptions.take(
                self.spec.key, reason, lambda: not self.abandoned, lambda late: self._adopt(asker, late)
            )
            self.hold = await self.asking(taking)

    def _adopt(self, asker: object, interruption: str) -> bool:
        """A reply after the deadline: hold it when what asked is still active."""
        if asker is not self.asker:
            return False
        self.hold = interruption
        return True

    async def asking(self, answer: Awaitable[str | None]) -> str | None:
        """Wait for the bridge; `INTERRUPTS` and a lock may call `abandon` meanwhile."""
        self.taking, self.abandoned = True, False
        try:
            return await answer
        finally:
            self.taking = False

    def abandon(self) -> None:
        """What the bridge is being asked for is no longer wanted; nothing otherwise."""
        if self.taking:
            self.abandoned = True

    def give_back(self) -> None:
        """Owe the `End` of what is held; `settle` sends it."""
        if self.hold is not None:
            self.pending_ends.append(self.hold)
            self.hold = None
        self.asker, self.over = None, True

    def sound(self) -> str | None:
        """What the take that is held said about the sound output; None when none is held."""
        return self.interruptions.output if self.interruptions and self.hold else None

    def log(self, event: str) -> None:
        self.journal.append((event, time.monotonic()))

    # --- section 1 -----------------------------------------------------------------------------

    @property
    def state(self) -> str:
        return self.forced_state or self.natural_state()

    def capabilities(self) -> list[str]:
        return list(self.spec.commands)

    def get_state(self) -> dict[str, Any]:
        return {
            "protocol": spec.PROTOCOL,
            "component": self.spec.key,
            "version": self.version,
            "ready": self.ready,
            "state": self.state,
            "capabilities": self.capabilities(),
            **({"features": list(self.FEATURES)} if self.FEATURES else {}),
            **({"sound": self.sound()} if spec.SOUND_TAKEOVER in self.FEATURES else {}),
            **self.extra_state(),
        }

    async def execute(self, text: str) -> str:
        """Answer one request. Never raises: an unexpected exception is `internal`."""
        try:
            request_id, request = parse_request(text, self.MAX_REQUEST_BYTES)
        except Refusal as refusal:
            return envelope("", error=refusal)
        remembered = self._replies.get(request_id)
        if remembered is not None:
            return remembered
        try:
            result = await self._dispatch(request)
            reply = envelope(request_id, result)
        except Refusal as refusal:
            reply = envelope(request_id, error=refusal)
        except Exception:
            reply = envelope(request_id, error=Refusal("internal", "an unexpected error happened"))
        self._remember(request_id, reply)
        self.changed()
        return reply

    async def _dispatch(self, request: dict[str, Any]) -> dict[str, Any]:
        command = request.get("command")
        if not isinstance(command, str):
            raise Refusal("invalid_request", "command must be a string")
        definition = self.spec.commands.get(command)
        if definition is None or command not in self.capabilities():
            raise Refusal("unsupported", "unknown command")
        arguments = {k: v for k, v in request.items() if k not in ("id", "command")}
        problem = spec.arguments_problem(definition, arguments)
        if problem:
            raise Refusal("invalid_request", problem)
        if command in self._fail:
            raise Refusal(self._fail.pop(command), f"{command} failed on request")
        if command == "get_state":
            return self.get_state()
        if self.taking and command in self.INTERRUPTS:
            return await self.handle(command, arguments)
        if self._running is not None:
            raise Refusal("busy", f"{self._running} is still running")
        self._running = command
        try:
            return await self.handle(command, arguments)
        finally:
            self._running = None

    def _remember(self, request_id: str, reply: str) -> None:
        self._replies[request_id] = reply
        while len(self._replies) > spec.REMEMBERED_REPLIES:
            self._replies.popitem(last=False)

    # --- changes, timers and test hooks --------------------------------------------------------

    def _snapshot(self) -> str:
        return json.dumps(self.get_state(), sort_keys=True)

    def changed(self) -> None:
        """Call `on_change` once if `get_state()` differs from what it was last time."""
        now = self._snapshot()
        if now != self._last:
            self._last = now
            self.on_change()

    def schedule(self, delay: float, callback: Callable[[], None]) -> int:
        self._timer_ids += 1
        self._timers.append((self.clock() + delay, self._timer_ids, callback))
        self._timers.sort()
        return self._timer_ids

    def cancel(self, timer: int) -> None:
        self._timers = [t for t in self._timers if t[1] != timer]

    def next_deadline(self) -> float | None:
        return self._timers[0][0] if self._timers else None

    def advance(self) -> None:
        """Run the timers that are due."""
        now = self.clock()
        while self._timers and self._timers[0][0] <= now:
            _, _, callback = self._timers.pop(0)
            callback()
        self.changed()

    def set_locked(self, locked: bool) -> None:
        was = self.locked
        self.locked = locked
        if locked and not was:
            self.on_lock()
        self.changed()

    def fail_next(self, command: str, code: str) -> None:
        if code not in spec.ERROR_CODES:
            raise ValueError(f"{code} is not an error code of the contract")
        self._fail[command] = code

    def force_state(self, state: str) -> None:
        if state not in self.spec.states:
            raise ValueError(f"{state} is not a state of {self.spec.key}")
        self.forced_state = state
        self.changed()
