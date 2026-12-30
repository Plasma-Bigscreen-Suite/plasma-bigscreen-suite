"""runit and dinit where they run services for this user. They keep each service running; the jobs
are run by a service of the suite's own, `bigscreen-suite supervise --timers`.

Neither knows the desktop session, and both may start before it. So every service is started
through `bigscreen-suite run NAME`, which waits for the session when the service belongs to one,
and the desktop's autostart runs `bigscreen-suite session`, which hands the session's environment
over and restarts those services in it.
"""

from __future__ import annotations

import shutil
import time
from collections.abc import Mapping
from pathlib import Path

from .. import probe
from . import session
from .spec import Restart, Spec
from .stored import Stored, quoted

TIMERS = "bigscreen-suite-timers"
WAITING = "waiting-"  # a file of this name and the service's: it waits for the session


class Native(Stored):
    login = "session"
    patience = 10.0

    def _timers(self) -> Spec:
        command = ("/usr/bin/env", "python3", str(self.ctx.paths.program), "supervise", "--timers")
        return Spec(TIMERS, command, "Plasma Bigscreen Suite: the nightly updates", {}, Restart("always"))

    def _command(self, spec: Spec) -> tuple[str, ...]:
        if spec.name == TIMERS:
            return spec.program
        return ("/usr/bin/env", "python3", str(self.ctx.paths.program), "run", spec.name)

    def _raw_state(self, spec: Spec) -> str:
        raise NotImplementedError

    def _write(self, spec: Spec, always: bool = True) -> int:
        """Write its files and have it started: now, and (`always`) whenever the manager starts."""
        raise NotImplementedError

    def _here(self, spec: Spec) -> bool:
        """Whether its files are."""
        raise NotImplementedError

    def _control(self, verb: str, spec: Spec) -> int:
        """start or restart, with its files there."""
        raise NotImplementedError

    def _start(self, spec: Spec) -> int:
        return self._begun("start", spec)

    def _restart(self, spec: Spec) -> int:
        return self._begun("restart", spec)

    def _begun(self, verb: str, spec: Spec) -> int:
        if self._here(spec):
            return self._control(verb, spec)
        return self._write(spec, self.store.enabled(spec.service))

    def _state(self, spec: Spec) -> str:
        found = self._raw_state(spec)
        waits = found == "active" and (self.runtime / f"{WAITING}{spec.name}").exists()
        return "inactive" if waits else found

    def _linked(self, spec: Spec, enabled: bool) -> int:
        if enabled:
            return self._write(spec)
        self._forget(spec)
        return 0

    def _written(self) -> int:
        self.ask("reload")
        return 0

    def _begin(self) -> int:
        if not self.ctx.paths.program.exists():
            return 1
        code = self._write(self._timers())
        environ = session.of_desktop(self.ctx)
        if environ and not session.handed_over(self.runtime):
            session.hand_over(environ, self.runtime)
        until = time.monotonic() + self.patience
        while code == 0 and self.ask("status") is None:
            if time.monotonic() >= until:
                return 1
            time.sleep(0.1)
        return code

    def _finish(self) -> None:
        self._forget(self._timers())

    def begin_session(self, environ: Mapping[str, str]) -> int:
        """What the autostart runs at login."""
        session.hand_over(environ, self.runtime)
        self.ask("session")
        specs = [s for s in self.store.specs().values() if s.session and not s.schedule]
        return max([self._restart(s) for s in specs if self.store.enabled(s.service)], default=0)


class Runit(Native):
    """A folder per service, linked into the folder a per-user runsvdir watches."""

    name = "runit-user"

    def _folder(self, spec: Spec) -> Path:
        return self.store.folder / "runit" / spec.name

    def _watched(self) -> Path:
        # Where the links were put before, else where the probe sees runsvdir look.
        kept = self.store.folder / "runit/watched"
        if kept.exists():
            return Path(kept.read_text(encoding="utf-8"))
        found = probe.value(self.ctx.init_facts(), "init.service_dir")
        return Path(found) if found else self.store.folder / "unwatched"

    def _made(self) -> bool:
        return (self.store.folder / "runit").exists()

    def _sv(self, verb: str, spec: Spec) -> int:
        return self.ctx.system.quiet(["sv", "-w", "10", verb, str(self._folder(spec))])

    def _ours(self, spec: Spec) -> bool:
        link = self._watched() / spec.name
        return link.is_symlink() and link.readlink() == self._folder(spec)

    _here = _ours

    def _write(self, spec: Spec, always: bool = True) -> int:
        folder, link = self._folder(spec), self._watched() / spec.name
        folder.mkdir(parents=True, exist_ok=True)
        run = folder / "run"
        run.write_text(
            f"#!/bin/sh\nexec {' '.join(quoted(part) for part in self._command(spec))}\n", encoding="utf-8"
        )
        run.chmod(0o755)
        down = folder / "down"  # with it, runit starts the service only when asked
        down.unlink(missing_ok=True) if always else down.touch()
        if not self._ours(spec):
            if link.is_symlink() or link.exists():
                self.ctx.out(f"{link} exists and is not the suite's; left as it is, so it is not started")
                return 1
            (folder.parent / "watched").write_text(str(link.parent), encoding="utf-8")
            link.symlink_to(folder)
        # runsvdir looks every five seconds.
        until = time.monotonic() + self.patience
        while self.ctx.system.output(["sv", "status", str(folder)]) is None:
            if time.monotonic() >= until:
                return 1
            time.sleep(0.1)
        return self._sv("start", spec)

    def _forget(self, spec: Spec) -> None:
        if self._ours(spec):
            self._sv("stop", spec)
            (self._watched() / spec.name).unlink()
        self._sv("exit", spec)
        shutil.rmtree(self._folder(spec), ignore_errors=True)

    def _control(self, verb: str, spec: Spec) -> int:
        return self._sv(verb, spec)

    def _stop(self, spec: Spec) -> int:
        return self._sv("stop", spec) if self._ours(spec) else 0

    def _raw_state(self, spec: Spec) -> str:
        said = self.ctx.system.output(["sv", "status", str(self._folder(spec))]) or ""
        if said.startswith("run:"):
            return "active"
        return "failed" if "want up" in said else "inactive"


class Dinit(Native):
    """A service file per service in ~/.config/dinit.d, enabled through dinitctl."""

    name = "dinit-user"

    def _folder(self) -> Path:
        return self.ctx.paths.config / "dinit.d"

    def _made(self) -> bool:
        return (self._folder() / TIMERS).exists()

    def _dinitctl(self, *arguments: str) -> int:
        return self.ctx.system.quiet(["dinitctl", "--user", *arguments])

    def _here(self, spec: Spec) -> bool:
        path = self._folder() / spec.name
        return path.exists() and MADE in path.read_text(encoding="utf-8")

    def _changed(self, spec: Spec) -> None:
        self._write(spec)  # its rules for starting it again are in the file

    def _write(self, spec: Spec, always: bool = True) -> int:
        path, rule = self._folder() / spec.name, spec.restart
        if path.exists() and not self._here(spec):
            self.ctx.out(f"{path} exists and is not the suite's; left as it is, so it is not started")
            return 1
        # In a value dinit reads "$" as the start of a variable and "\\" as an escape.
        words = [
            '"' + "".join("\\" + c if c in '"\\' else ("$$" if c == "$" else c) for c in part) + '"'
            for part in self._command(spec)
        ]
        again = {"no": "no", "on-failure": "on-failure", "always": "yes"}[rule.when]
        text = (
            f"{MADE}\ntype = process\ncommand = {' '.join(words)}\nrestart = {again}\n"
            f"restart-delay = {rule.delay:g}\nrestart-limit-interval = {rule.within:g}\n"
            f"restart-limit-count = {rule.limit}\nstop-timeout = 10\n"
        )
        if not path.exists() or path.read_text(encoding="utf-8") != text:
            self._dinitctl("stop", spec.name)
            self._dinitctl("unload", spec.name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return self._dinitctl("enable" if always else "start", spec.name)

    def _forget(self, spec: Spec) -> None:
        path = self._folder() / spec.name
        if self._here(spec):
            for verb in ("disable", "stop", "unload"):
                self._dinitctl(verb, spec.name)
            (self._folder() / "boot.d" / spec.name).unlink(missing_ok=True)
            path.unlink()

    def _control(self, verb: str, spec: Spec) -> int:
        if verb == "restart":
            self._dinitctl("stop", spec.name)
        return self._dinitctl("start", spec.name)

    def _stop(self, spec: Spec) -> int:
        return self._dinitctl("stop", spec.name) if self._here(spec) else 0

    def _raw_state(self, spec: Spec) -> str:
        said = self.ctx.system.output(["dinitctl", "--user", "status", spec.name]) or ""
        if "State: STARTED" in said:
            return "active"
        return "failed" if "terminated" in said else "inactive"


MADE = "# Made by bigscreen-suite; written again at every install."
