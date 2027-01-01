"""Who decides whether a reference on a card still works (contracts.md section 7, "References").

With `BIGSCREEN_INTEGRATION` set to a checkout of ha-bigscreen-bridge, its own `references.py`, which needs
nothing of Home Assistant; the package around it does and is not run. Else `Rules`, a copy of what section 7
says, as far as a choice made on the television goes.
"""

from __future__ import annotations

import importlib
import os
import secrets
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

VARIABLE = "BIGSCREEN_INTEGRATION"
LASTS = 300.0  # seconds


class Refused(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Rules:
    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._sets: list[tuple[str, str | None, float, dict[str, Any]]] = []
        self._used: set[str] = set()

    def issue(self, entry_id: str, user_id: str | None, targets: Sequence[Any]) -> tuple[str, list[str]]:
        result_set, refs = secrets.token_urlsafe(16), [secrets.token_urlsafe(16) for _ in targets]
        self._sets.append((entry_id, user_id, self._clock(), dict(zip(refs, targets, strict=True))))
        return result_set, refs

    def redeem(self, ref: str, entry_id: str, user_id: str | None, *, from_tv: bool) -> Any:
        assert from_tv and user_id is None
        for number, (entry, user, issued, targets) in enumerate(self._sets):
            if ref not in targets:
                continue
            if any((entry, user) == later[:2] for later in self._sets[number + 1 :]):
                raise Refused("superseded")
            if self._clock() - issued >= LASTS:
                raise Refused("expired")
            if entry != entry_id:
                raise Refused("wrong_tv")
            if ref in self._used:
                raise Refused("used")
            self._used.add(ref)
            return targets[ref]
        raise Refused("unknown_reference")


def references(clock: Callable[[], float]) -> Any:
    source = os.environ.get(VARIABLE)
    if not source:
        return Rules(clock)
    folder = Path(source).resolve() / "custom_components" / "bigscreen_bridge"
    assert (folder / "references.py").is_file(), f"{VARIABLE}: no references.py in {folder}"
    package = ModuleType("integration_under_test")  # not its __init__, which imports Home Assistant
    package.__path__ = [str(folder)]
    sys.modules[package.__name__] = package
    return importlib.import_module(f"{package.__name__}.references").References(clock)
