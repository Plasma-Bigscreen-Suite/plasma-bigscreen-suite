"""Which components and applications a command acts on: `--only`, `--apps` and `--all`.

- nothing: the core set, every component (bridge, remote, glance, ambient, assist), no application;
- `--only a,b`: exactly those, components or applications, and nothing else;
- `--apps a,b`: those applications as well (with the core set, unless `--only` narrows it);
- `--all`: every application as well.
Names are keys (bridge, stremio-tv...) or repository names (bigscreen-bridge, VacuumTube...).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .apps import APPS, App
from .components import COMPONENTS, Component, UsageError


@dataclass
class Selection:
    components: list[Component] = field(default_factory=list)
    apps: list[App] = field(default_factory=list)
    named: frozenset[str] = frozenset()  # repositories asked for by name, not by default or --all


def _words(text: str | None) -> list[str]:
    return [word.strip() for word in (text or "").split(",") if word.strip()]


def _names() -> dict[str, Component | App]:
    names: dict[str, Component | App] = {}
    for item in (*COMPONENTS, *APPS):
        names[item.repo] = names[item.key] = item
    return names


def choose(only: str | None = None, apps: str | None = None, everything: bool = False) -> Selection:
    names = _names()
    keys = ", ".join([c.key for c in COMPONENTS] + [a.key for a in APPS])
    picked: list[Component | App] = []
    for word in _words(only) + _words(apps):
        if word not in names:
            raise UsageError(f"unknown component or application {word!r}; choose from {keys}")
        picked.append(names[word])
    for word in _words(apps):
        if not isinstance(names[word], App):
            raise UsageError(f"{word} is not an application; --apps takes {', '.join(a.key for a in APPS)}")
    core = [c for c in COMPONENTS if c in picked] if _words(only) else list(COMPONENTS)
    chosen = [a for a in APPS if everything or a in picked]
    return Selection(core, chosen, frozenset(item.repo for item in picked))
