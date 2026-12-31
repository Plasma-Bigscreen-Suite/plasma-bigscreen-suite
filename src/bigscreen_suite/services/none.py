"""A system where nothing can start a service for this user. A component's own updater can still be
run by hand, when its release says how (services.json)."""

from __future__ import annotations

import contextlib
import subprocess

from ..components import COMPONENTS, Component
from ..system import Unit
from . import spec as specs
from .base import MISSING, SHIPPED, Backend
from .spec import Spec, SpecError


class Nothing(Backend):
    name = "none"
    updates = "none"

    def _job(self, name: str) -> Spec | None:
        for component in COMPONENTS:
            with contextlib.suppress(SpecError):
                for spec in specs.shipped(component.data(self.ctx.paths) / SHIPPED, component.repo):
                    if spec.schedule and spec.service == name:
                        return spec
        return None

    def unit(self, name: str) -> Unit:
        return Unit("loaded", "inactive", "static") if self._job(name) else MISSING

    def start(self, name: str) -> int:
        """A job, here and now: nothing else would."""
        job = self._job(name)
        if job is None:
            return 1
        environ = {**self.ctx.system.environ, **self.environment(), **job.environment}
        try:
            return subprocess.run(job.program, env=environ, stdin=subprocess.DEVNULL).returncode
        except OSError as error:
            self.ctx.out(f"cannot start {job.program[0]}: {error}")
            return 1

    def enable(self, name: str) -> int:
        return 1

    disable = stop = restart = enable

    def logs(self, name: str, lines: int = 0) -> str:
        return "its own output"

    def adopt(self, component: Component, auto_update: bool) -> bool:
        self.ctx.out(f"{component.repo}: nothing here starts services, so start its program yourself.")
        return True

    def release(self, component: Component) -> bool:
        return False

    def install_suite(self, auto_update: bool) -> bool:
        self.ctx.out(
            "Nothing here starts services or nightly updates (no user service manager and no Plasma "
            "session to start them from); update with: bigscreen-suite update"
        )
        return True

    def remove_suite(self) -> None:
        """Nothing was made."""

    def created(self) -> bool:
        return False

    def leave(self) -> dict[str, bool]:
        return {}
