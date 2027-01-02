"""The checks as plain async functions, registered with an id and a contract section."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from typing import Any

COMPONENTS = frozenset({"glance", "ambient", "assist"})
# What a check may need beyond the component itself:
#   lock            the kit's FakeScreenSaver is the session's lock state
#   bridge          the kit's FakeBridge owns org.bigscreen.Bridge
#   trusted_origin  the origin the component was told to trust (--trusted-origin)
#   launch          the kit started the component and can start a second copy
#   peers           the kit may put fake components and players on the bus
NEEDS = frozenset({"lock", "bridge", "trusted_origin", "launch", "peers"})

# Time bounds. Each is an upper bound polled every POLL seconds, not a sleep; raise one only with
# a measured reason.
POLL = 0.02
SIGNAL_WINDOW = 2.0  # a signal or a property change after a change
QUIET_WINDOW = 1.5  # how long "no signal" is watched
EXPIRY_WINDOW = 3.0  # duration: 1 is over, cancel is back to idle
CHECK_TIMEOUT = 120.0


class ContractViolation(AssertionError):
    """The component broke a rule of docs/contracts.md; the message names the rule."""


class Skipped(Exception):
    """The check cannot run against this target; the message says why."""


def expect(condition: object, message: str) -> None:
    if not condition:
        raise ContractViolation(message)


# A check takes a client.Target (not imported here: client imports this module).
CheckFunction = Callable[[Any], Awaitable[None]]


@dataclass(frozen=True)
class Check:
    id: str
    section: str
    components: frozenset[str]
    needs: frozenset[str]
    function: CheckFunction
    summary: str


@dataclass(frozen=True)
class Result:
    id: str
    status: str  # "passed" | "failed" | "skipped"
    detail: str
    seconds: float


REGISTRY: dict[str, Check] = {}


def register(
    check_id: str,
    section: str,
    function: CheckFunction,
    components: Iterable[str] = COMPONENTS,
    needs: Iterable[str] = (),
    summary: str | None = None,
) -> Check:
    if check_id in REGISTRY:
        raise ValueError(f"the check {check_id} is already registered")
    unknown = set(needs) - NEEDS
    if unknown:
        raise ValueError(f"unknown needs {sorted(unknown)} for {check_id}")
    if not set(components) <= COMPONENTS:
        raise ValueError(f"unknown components for {check_id}")
    text = summary if summary is not None else (function.__doc__ or "").strip().splitlines()[0]
    entry = Check(check_id, section, frozenset(components), frozenset(needs), function, text)
    REGISTRY[check_id] = entry
    return entry


def check(
    check_id: str, section: str, components: Iterable[str] = COMPONENTS, needs: Iterable[str] = ()
) -> Callable[[CheckFunction], CheckFunction]:
    """Register the decorated async function; its first docstring line is the summary."""

    def decorator(function: CheckFunction) -> CheckFunction:
        register(check_id, section, function, components, needs)
        return function

    return decorator


def load() -> dict[str, Check]:
    """Every check of the kit."""
    from .checks import ambient, assist, assist_input, common, glance  # noqa: F401 - registers the checks

    return REGISTRY


def select(component: str, expression: str | None = None) -> list[Check]:
    """The checks of a component, in registration order; `expression` keeps ids containing it."""
    return [
        entry
        for entry in load().values()
        if component in entry.components and (not expression or expression in entry.id)
    ]


async def run_check(entry: Check, target: Any, timeout: float = CHECK_TIMEOUT) -> Result:  # noqa: ASYNC109
    """Run one check: never raises, the outcome is in the Result."""
    started = time.monotonic()

    def result(status: str, detail: str) -> Result:
        return Result(entry.id, status, detail, round(time.monotonic() - started, 3))

    missing = sorted(entry.needs - target.available)
    if missing:
        return result("skipped", "needs " + ", ".join(missing) + ": " + target.why_missing(missing))
    try:
        await asyncio.wait_for(_run(entry, target), timeout)
    except Skipped as reason:
        return result("skipped", str(reason))
    except ContractViolation as violation:
        return result("failed", f"[contracts.md section {entry.section}] {violation}")
    except TimeoutError:
        return result("failed", f"the check did not finish within {timeout:g} s")
    except Exception as error:  # a crash of the component or of the transport is a failure too
        return result("failed", f"the check stopped on {type(error).__name__}: {error}")
    return result("passed", "; ".join(target.notes))


async def _run(entry: Check, target: Any) -> None:
    target.notes.clear()
    await target.reset()
    await entry.function(target)
