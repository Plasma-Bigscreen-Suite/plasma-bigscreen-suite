"""The desktop's autostart and `bigscreen-suite supervise`: works wherever a Plasma session does."""

from __future__ import annotations

import subprocess
import time

from . import running, session, supervisor
from .base import WAITING
from .spec import Spec
from .stored import Stored


class Xdg(Stored):
    name = "xdg-supervisor"
    login = "supervise"
    patience = 10.0  # seconds a supervisor gets to answer after it was started

    def _state(self, spec: Spec) -> str:
        alone = self.ask("status") is None and not session.of_desktop(self.ctx)
        if alone and self.store.enabled(spec.service):
            return WAITING  # the next login starts the supervisor, and that the service
        return self._job(spec)

    def _tell(self, do: str, spec: Spec) -> int:
        """Without a supervisor nothing runs, and what is enabled starts with the next one."""
        answer = self.ask(do, spec.name)
        return 0 if answer is None or answer.get("ok") else 1

    def _start(self, spec: Spec) -> int:
        self.ask("reload")
        if self.ask("start", spec.name) is None:
            return self._begin() if session.of_desktop(self.ctx) else 1
        return 0

    def _linked(self, spec: Spec, enabled: bool) -> int:
        self.ask("reload")
        return self._tell("start" if enabled else "stop", spec)

    def _stop(self, spec: Spec) -> int:
        return self._tell("stop", spec)

    def _restart(self, spec: Spec) -> int:
        return self._tell("restart", spec)

    def _written(self) -> int:
        self.ask("reload")
        return 0

    def _begin(self) -> int:
        """Start the supervisor in the session that runs, as its login would have."""
        if self.ask("status") is not None:
            return 0
        environ = session.of_desktop(self.ctx)
        if not environ:
            return 0
        if not self.ctx.paths.program.exists():
            return 1
        subprocess.Popen(
            ["/usr/bin/env", "python3", str(self.ctx.paths.program), self.login],
            env=environ,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        until = time.monotonic() + self.patience
        while self.ask("status") is None:
            if time.monotonic() >= until:
                return 1
            time.sleep(0.1)
        return 0

    def _finish(self) -> None:
        if self.ask("quit") is None:
            # One that was killed may have left its services running.
            with supervisor.alone(session.private(self.runtime), 1) as held:
                if held:
                    running.end_left(self.ctx.paths.state, supervisor.STOPPING)
            return
        until = time.monotonic() + self.patience * 2
        while self.ask("status") is not None and time.monotonic() < until:
            time.sleep(0.1)
