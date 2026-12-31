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

    def _state(self, spec: Spec) -> str:
        if self.ask("status") is None:
            if self._out_of_reach():
                return "unknown"
            if self.store.enabled(spec.service) and not session.of_desktop(self.ctx):
                return WAITING  # the next login starts the supervisor, and that the service
        return self._job(spec)

    def _out_of_reach(self) -> bool:
        """One that did not answer runs, or may."""
        records = self.ctx.paths.state
        return running.where(records) is not None or running.away(records)

    def _nobody(self) -> bool:
        """Make sure that no supervisor runs, and end what one that was killed left."""
        if not self._out_of_reach():
            with supervisor.alone(session.private(self.runtime), 1, end=False) as held:
                if held:
                    running.end_left(self.ctx.paths.state, supervisor.STOPPING)
                    return True
        self.ctx.out("The supervisor of the services cannot be reached from here; try it in your session.")
        return False

    def _tell(self, do: str, spec: Spec) -> int:
        """What nobody answered is done only when nobody is there: then nothing runs, and what is
        enabled starts at the next login."""
        answer = self.ask(do, spec.name)
        if answer is not None:
            return 0 if answer.get("ok") else 1
        if do != "stop" and session.of_desktop(self.ctx):
            return self._begin_with(spec)
        return 0 if self._nobody() and (do == "stop" or self.store.enabled(spec.service)) else 1

    def _begin_with(self, spec: Spec) -> int:
        code = self._begin()
        return code or (0 if (self.ask("start", spec.name) or {}).get("ok") else 1)

    def _start(self, spec: Spec) -> int:
        self.ask("reload")
        if self.ask("start", spec.name) is None:
            return self._begin_with(spec) if session.of_desktop(self.ctx) else 1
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
        if self._out_of_reach() or not self.ctx.paths.program.exists():
            return 1  # a second one beside it would end it, or start everything twice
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
        if not self._quit():
            # One that was killed may have left its services running.
            with supervisor.alone(session.private(self.runtime), 1) as held:
                if held:
                    running.end_left(self.ctx.paths.state, supervisor.STOPPING)
