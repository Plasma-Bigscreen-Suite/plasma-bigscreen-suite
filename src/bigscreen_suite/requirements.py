"""What each part of the suite needs, and whether this system has it (docs/contracts.md, section 16).

A declaration is data: requirements over the probe's facts, and the features that are lost when an
optional one is not met. `evaluate` compares a declaration with a report's facts and touches
nothing, so any recorded report can be tried against any declaration.

A comparison with a fact nobody could read is neither met nor unmet: the requirement's `unknown`
says whether to assume it (the default; the verdict names it) or to require an answer.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field

from . import probe

SCHEMA = 1
OK, LIMITED, BLOCKED, UNSURE = "ok", "limited", "blocked", "unknown"
USABLE = {OK: "usable", LIMITED: "usable with limitations", BLOCKED: "not usable", UNSURE: "cannot tell"}
OPERATORS = ("is", "in", "min", "max_exclusive", "matches")
COMBINATORS = ("all", "any", "not")
REMEDIES = ("package", "system-update", "root-step", "build", "text")
RELEASE = re.compile(r"\d+\.\d+\.\d+")
CODE = re.compile(r"[a-z][a-z0-9-]*\.[a-z0-9-]+")
# A step for root that is still to be done is not a reason to refuse: the suite prints it and
# waits ("needs root steps"), so it never decides the state.
ROOT_STEP = "root-step"


class RequirementsError(ValueError):
    """A declaration this release cannot read; the message says where."""


@dataclass(frozen=True)
class Unmet:
    """One requirement that is not met, with what was found and the way out."""

    id: str
    code: str
    why: str
    found: str
    wanted: str
    remedy: Mapping = field(default_factory=dict)
    undecided: bool = False  # nobody could tell, and the declaration asks for an answer


@dataclass(frozen=True)
class Lost:
    """A feature this system cannot offer, and what still works without it."""

    feature: str
    title: str
    without: str
    unmet: tuple[Unmet, ...]


@dataclass(frozen=True)
class Verdict:
    component: str
    state: str
    unmet: tuple[Unmet, ...] = ()
    limited: tuple[Lost, ...] = ()
    steps: tuple[Unmet, ...] = ()  # what root still has to do; never part of `state`
    assumed: tuple[str, ...] = ()  # requirement ids that passed because nobody could tell
    # How it would be installed: {"binary": "prebuilt", "build" or "none", "service" and "updates":
    # what runs them}. "none": it has no compiled program, or none can be had here.
    plan: Mapping = field(default_factory=dict)
    facts: tuple[str, ...] = ()  # the facts it was made from

    @property
    def usable(self) -> bool:
        return self.state in (OK, LIMITED)


def _condition(at: str, item: Mapping) -> None:
    keys = [key for key in (*COMBINATORS, "fact") if key in item]
    if len(keys) != 1:
        raise RequirementsError(f"{at}: needs exactly one of fact, all, any, not")
    if keys[0] != "fact":
        inner = [item["not"]] if keys[0] == "not" else item[keys[0]]
        if not isinstance(inner, list) or not inner or not all(isinstance(i, dict) for i in inner):
            raise RequirementsError(f"{at}: {keys[0]} needs conditions")
        for index, condition in enumerate(inner):
            _condition(f"{at}.{keys[0]}[{index}]", condition)
        return
    if str(item["fact"]).startswith("packaging."):
        # A system is judged by what it has, never by its name or its package manager.
        raise RequirementsError(f"{at}: {item['fact']} may not decide anything")
    if len([key for key in OPERATORS if key in item]) != 1:
        raise RequirementsError(f"{at}: needs exactly one of {', '.join(OPERATORS)}")


def _requirement(at: str, item: Mapping) -> None:
    for key in ("id", "why"):
        if not isinstance(item.get(key), str) or not item[key]:
            raise RequirementsError(f"{at}: {key} is missing")
    at = f"{at}.{item['id']}"
    if not CODE.fullmatch(str(item.get("code", ""))):
        raise RequirementsError(f"{at}: code must look like area.what")
    if item.get("unknown", "assume") not in ("assume", "require"):
        raise RequirementsError(f"{at}: unknown must be assume or require")
    if item.get("when", "always") not in ("always", "install"):
        raise RequirementsError(f"{at}: when must be always or install")
    if "fixed_in" in item and not RELEASE.fullmatch(str(item["fixed_in"])):
        raise RequirementsError(f"{at}: fixed_in must be a release, like 1.2.3")
    if (item.get("remedy") or {}).get("kind") not in REMEDIES:
        raise RequirementsError(f"{at}: remedy.kind must be one of {', '.join(REMEDIES)}")
    for key in ("first", "then"):
        lines = item["remedy"].get(key, [])
        if not isinstance(lines, list) or not all(isinstance(line, str) for line in lines):
            raise RequirementsError(f"{at}: remedy.{key} must be lines")
    _condition(at, item)


def check(declaration: Mapping) -> Mapping:
    """The declaration, when this release can read all of it; RequirementsError otherwise."""
    if declaration.get("schema") != SCHEMA:
        raise RequirementsError(f"schema must be {SCHEMA}")
    name = declaration.get("component")
    if not isinstance(name, str) or not name:
        raise RequirementsError("component is missing")
    for item in declaration.get("requires", []):
        _requirement(name, item)
    for feature in declaration.get("features", []):
        for key in ("id", "title", "without"):
            if not feature.get(key):
                raise RequirementsError(f"{name}: a feature's {key} is missing")
        for item in feature.get("requires", []):
            _requirement(f"{name}.{feature['id']}", item)
    return declaration


def load(text: str) -> dict[str, Mapping]:
    """{component: declaration} from a file of declarations."""
    raw = json.loads(text)
    if raw.get("schema") != SCHEMA:
        raise RequirementsError(f"schema must be {SCHEMA}")
    return {check(item)["component"]: item for item in raw["declarations"]}


def every(declarations: Mapping[str, Mapping]) -> Iterator[Mapping]:
    """Each requirement of each declaration, its features' included."""
    for declaration in declarations.values():
        yield from declaration.get("requires", [])
        for feature in declaration.get("features", []):
            yield from feature.get("requires", [])


def _numbers(version: str) -> list[int]:
    return [int(part) for part in (probe.leading_version(version) or "0").split(".")]


def _below(one: str, other: str) -> bool:
    """one < other as versions; 6.12 and 6.12.0 are the same."""
    first, second = _numbers(one), _numbers(other)
    length = max(len(first), len(second))
    return first + [0] * (length - len(first)) < second + [0] * (length - len(second))


def _met(item: Mapping, facts: Mapping) -> bool | None:
    """Whether a condition holds; None when an unknown fact leaves it open."""
    if "not" in item:
        inner = _met(item["not"], facts)
        return None if inner is None else not inner
    if "all" in item:
        results = [_met(i, facts) for i in item["all"]]
        return False if False in results else (None if None in results else True)
    if "any" in item:
        results = [_met(i, facts) for i in item["any"]]
        return True if True in results else (None if None in results else False)
    value = probe.value(facts, item["fact"])
    if value is None:
        return None
    if "is" in item:
        return value == item["is"]
    if "in" in item:
        return value in item["in"]
    if "min" in item:
        return not _below(str(value), item["min"])
    if "max_exclusive" in item:
        return _below(str(value), item["max_exclusive"])
    return re.search(item["matches"], str(value)) is not None


def _names(item: Mapping) -> list[str]:
    """The facts a condition reads."""
    if "fact" in item:
        return [item["fact"]]
    inner = [item["not"]] if "not" in item else item.get("all") or item["any"]
    return [name for i in inner for name in _names(i)]


def facts_of(declaration: Mapping) -> list[str]:
    """Every fact the declaration's verdict is made from, once."""
    return sorted({name for item in every({"": declaration}) for name in _names(item)})


def _wanted(item: Mapping) -> str:
    if "fact" in item:
        key = next(key for key in OPERATORS if key in item)
        return f"{item['fact']} {key} {json.dumps(item[key])}"
    if "not" in item:
        return f"not ({_wanted(item['not'])})"
    key = "all" if "all" in item else "any"
    return f" {'and' if key == 'all' else 'or'} ".join(_wanted(i) for i in item[key])


def _found(item: Mapping, facts: Mapping) -> str:
    return ", ".join(f"{n}={json.dumps(probe.value(facts, n))}" for n in dict.fromkeys(_names(item)))


def _lifted(item: Mapping, version: str | None) -> bool:
    """Whether release `version` is one that no longer has this requirement."""
    known = version is not None and probe.leading_version(version) is not None
    return "fixed_in" in item and known and not _below(str(version), item["fixed_in"])


def evaluate(
    declaration: Mapping, facts: Mapping, installed: bool = False, version: str | None = None
) -> Verdict:
    """What this system can do for one component. `installed`: it is there already, so what only
    its installation needs (`when: install`) is not asked. `version`: the release it is about; what
    a release before it was rid of (`fixed_in`) is not asked. None: every requirement is."""
    assumed: list[str] = []

    def unmet(items) -> list[Unmet]:
        found = []
        for item in items:
            if (installed and item.get("when") == "install") or _lifted(item, version):
                continue
            met = _met(item, facts)
            if met is None and item.get("unknown", "assume") == "assume":
                assumed.append(item["id"])
            elif not met:
                about = (_found(item, facts), _wanted(item), item["remedy"], met is None)
                found.append(Unmet(item["id"], item["code"], item["why"], *about))
        return found

    missing = unmet(declaration.get("requires", []))
    steps = tuple(u for u in missing if u.remedy["kind"] == ROOT_STEP)
    hard = tuple(u for u in missing if u.remedy["kind"] != ROOT_STEP)
    limited = []
    for feature in declaration.get("features", []):
        lost = unmet(feature.get("requires", []))
        if lost:
            limited.append(Lost(feature["id"], feature["title"], feature["without"], tuple(lost)))
    state = LIMITED if limited else OK
    if hard:
        state = UNSURE if all(u.undecided for u in hard) else BLOCKED
    return Verdict(
        declaration["component"],
        state,
        hard,
        tuple(limited),
        steps,
        tuple(dict.fromkeys(assumed)),
        facts=tuple(facts_of(declaration)),
    )
