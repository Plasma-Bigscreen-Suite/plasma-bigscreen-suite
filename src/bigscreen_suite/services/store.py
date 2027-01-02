"""What the backends without unit files of their own keep, in <data>/bigscreen-suite/services/:
one description per service, and settings.json with what is enabled (the automatic-update setting
among it). The files are the same for all of them, so moving between them moves nothing here."""

from __future__ import annotations

import contextlib
import fcntl
import os
import shutil
from collections.abc import Iterator

from .. import state
from ..paths import Paths
from . import spec as specs
from .spec import Spec, SpecError

SETTINGS = "settings.json"


class Store:
    def __init__(self, paths: Paths) -> None:
        self.folder = paths.suite / "services"

    @contextlib.contextmanager
    def _held(self) -> Iterator[None]:
        """One writer at a time: a settings screen and an install may meet."""
        self.folder.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.folder / "lock", os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)

    def specs(self) -> dict[str, Spec]:
        found = {}
        for path in sorted(self.folder.glob("*.json")):
            if path.name == SETTINGS:
                continue
            with contextlib.suppress(SpecError):  # a damaged one is a service that is not installed
                item = specs.read(state.read(path))
                found[item.name] = item
        return found

    def put(self, item: Spec) -> None:
        with self._held():
            state.write(self.folder / f"{item.name}.json", item.as_json())

    def drop(self, item: Spec) -> None:
        with self._held():
            (self.folder / f"{item.name}.json").unlink(missing_ok=True)
            enabled = self._enabled()
            for name in (item.service, item.timer):
                enabled.pop(name, None)
            state.write(self.folder / SETTINGS, {"enabled": enabled})

    def _enabled(self) -> dict:
        enabled = state.read(self.folder / SETTINGS).get("enabled")
        return enabled if isinstance(enabled, dict) else {}

    def enabled(self, name: str) -> bool:
        return self._enabled().get(name) is True

    def set_enabled(self, name: str, enabled: bool) -> None:
        with self._held():
            state.write(self.folder / SETTINGS, {"enabled": {**self._enabled(), name: enabled}})

    def remove(self) -> None:
        shutil.rmtree(self.folder, ignore_errors=True)
