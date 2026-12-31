"""One description of a service or a job, whatever runs it (docs/contracts.md, section 19)."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path

SCHEMA = 1
NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
CLOCK = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")
RESTARTS = ("no", "on-failure", "always")
AFTER = ("session", "pipewire", "network")


class SpecError(ValueError):
    """A description this release cannot use; the message says where."""


@dataclass(frozen=True)
class Restart:
    """When to start it again, after how many seconds, and at most how often within a time."""

    when: str = "on-failure"
    delay: float = 2
    limit: int = 5
    within: float = 60


@dataclass(frozen=True)
class Schedule:
    """Daily at `at` plus this computer's share of `spread` seconds; a night missed is made up for
    later, and it runs `after_session` seconds after each start of the session."""

    at: str
    spread: int = 1800
    after_session: int = 120


@dataclass(frozen=True)
class Spec:
    name: str
    program: tuple[str, ...]
    description: str = ""
    environment: Mapping[str, str] = field(default_factory=dict)
    restart: Restart = field(default_factory=Restart)
    after: tuple[str, ...] = ()  # "session": it belongs to the graphical session
    bus_name: str = ""
    schedule: Schedule | None = None  # a job, run at times, rather than a service that stays

    @property
    def service(self) -> str:
        return f"{self.name}.service"

    @property
    def timer(self) -> str:
        return f"{self.name}.timer"

    @property
    def session(self) -> bool:
        return "session" in self.after

    def as_json(self) -> dict:
        return {"schema": SCHEMA, **asdict(self)}


DAY = 24 * 60 * 60
MOST = {"delay": DAY, "limit": 10_000, "within": 7 * DAY}
MOST_OF_SCHEDULE = {"spread": DAY, "after_session": DAY}


def _numbers(at: str, raw: Mapping, most: Mapping[str, int]) -> None:
    for name, limit in most.items():
        value = raw.get(name, 0)
        whole = name == "limit"
        if isinstance(value, bool) or not isinstance(value, int if whole else int | float):
            raise SpecError(f"{at}: {name} must be a {'whole ' if whole else ''}number")
        if not 0 <= value <= limit:
            raise SpecError(f"{at}: {name} must be from 0 to {limit}")


def _text(at: str, value) -> str:
    # One line: it becomes part of files that are read line by line.
    if not isinstance(value, str) or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise SpecError(f"{at}: must be one line of text")
    return value


def read(raw) -> Spec:
    """The Spec in a JSON object; unknown keys are passed over, wrong values refused."""
    if not isinstance(raw, dict) or not NAME.fullmatch(str(raw.get("name", ""))):
        raise SpecError("a service needs a name of small letters, digits and dashes")
    at = raw["name"]
    if raw.get("schema", SCHEMA) != SCHEMA:
        raise SpecError(f"{at}: schema must be {SCHEMA}")
    program = raw.get("program")
    if not isinstance(program, list) or not program:
        raise SpecError(f"{at}: program must be a list")
    program = tuple(_text(f"{at}: program", part) for part in program)
    if not program[0].startswith("/"):
        raise SpecError(f"{at}: program must be an absolute path")
    environment = raw.get("environment") or {}
    restart, schedule = raw.get("restart") or {}, raw.get("schedule")
    after = raw.get("after") or []
    if not all(isinstance(part, dict) for part in (environment, restart, schedule or {})):
        raise SpecError(f"{at}: environment, restart and schedule must be objects")
    for key, value in environment.items():
        if not re.fullmatch(r"[A-Za-z_]\w*", key):
            raise SpecError(f"{at}: {key!r} is not the name of a variable")
        _text(f"{at}: {key}", value)
    if not isinstance(after, list) or not all(word in AFTER for word in after):
        raise SpecError(f"{at}: after may hold {', '.join(AFTER)}")
    _numbers(at, restart, MOST)
    if restart.get("when", "no") not in RESTARTS:
        raise SpecError(f"{at}: restart.when must be one of {', '.join(RESTARTS)}")
    if schedule is not None:
        _numbers(at, schedule, MOST_OF_SCHEDULE)
        if not CLOCK.fullmatch(str(schedule.get("at", ""))):
            raise SpecError(f"{at}: schedule.at must be a time such as 04:40")

    def known(raw: Mapping, names: tuple[str, ...]) -> dict:
        return {name: raw[name] for name in names if name in raw}

    return Spec(
        name=at,
        program=program,
        description=_text(f"{at}: description", raw.get("description", "")),
        environment=dict(environment),
        restart=Restart(**known(restart, ("when", "delay", "limit", "within"))),
        after=tuple(after),
        bus_name=_text(f"{at}: bus_name", raw.get("bus_name", "")),
        schedule=Schedule(**known(schedule, ("at", "spread", "after_session"))) if schedule else None,
    )


def shipped(path: Path, repo: str) -> list[Spec]:
    """The services a component's installer left in its services.json: `repo` itself and names that
    begin with it, no others."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise SpecError(f"{path}: {error}") from None
    if not isinstance(raw, dict) or raw.get("schema") != SCHEMA or not isinstance(raw.get("services"), list):
        raise SpecError(f"{path}: not a list of services of schema {SCHEMA}")
    specs = [read(item) for item in raw["services"]]
    for spec in specs:
        if spec.name != repo and not spec.name.startswith(f"{repo}-"):
            raise SpecError(f"{path}: {spec.name} is not a service of {repo}")
    return specs


def suite(program: Path) -> Spec:
    """The suite's own nightly run, as data/bigscreen-suite-update.{service.in,timer} say it."""
    return Spec(
        name="bigscreen-suite-update",
        description="Plasma Bigscreen Suite: update the suite's command and check the components' "
        "update timers",
        program=("/usr/bin/env", "python3", str(program), "maintain"),
        restart=Restart(delay=600, limit=6, within=7200),
        schedule=Schedule(at="05:20", spread=1800, after_session=120),
    )
