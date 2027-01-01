"""runit and dinit where they run services for this user. They keep each service running; the jobs
are run by a service of the suite's own, `bigscreen-suite supervise --timers`.

Neither knows the desktop session, and both may start before it. So every service is started
through `bigscreen-suite run NAME`, which waits for the session when the service belongs to one,
and the desktop's autostart runs `bigscreen-suite session`, which hands the session's environment
over and restarts those services in it.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import time
from collections.abc import Iterator, Mapping
from pathlib import Path

from .. import probe, state
from . import session
from .base import WAITING
from .spec import Restart, Spec
from .stored import Stored, quoted

TIMERS = "bigscreen-suite-timers"
MARK = "waiting-"  # a file of this name and the service's: `run` has not become the service yet


class Native(Stored):
    login = "session"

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

    def _begin_service(self, spec: Spec) -> int:
        """Start it, with its files there."""
        raise NotImplementedError

    def _start(self, spec: Spec) -> int:
        return self._begun("start", spec)

    def _restart(self, spec: Spec) -> int:
        return self._begun("restart", spec)

    def _begun(self, verb: str, spec: Spec) -> int:
        if self._here(spec):
            if verb == "restart":
                self._stop(spec)
            return self._begin_service(spec)
        return self._put(spec, self.store.enabled(spec.service))

    def _put(self, spec: Spec, always: bool = True) -> int:
        """`_write`, and what to do when its files cannot be written."""
        with self._saying(spec):
            return self._write(spec, always)
        return 1

    @contextlib.contextmanager
    def _saying(self, spec: Spec) -> Iterator[None]:
        try:
            yield
        except OSError as error:
            place = Path(error.filename2 or error.filename or self._place())
            place = place if place == self._place() else place.parent
            self.ctx.out(f"{spec.name}: {place} cannot be written: {error.strerror}")
            if isinstance(error, PermissionError):
                chown = self.ctx.guide().root(f"chown {os.getuid()}:{os.getgid()} {place}")
                self.ctx.out(f"    make it yours: {chown}")
            self.ctx.out("    then run the same bigscreen-suite install again")

    def _place(self) -> Path:
        """The service manager's folder for this user's services."""
        raise NotImplementedError

    def _state(self, spec: Spec) -> str:
        # Looked at first: one that waited then may have begun, and ended, before the manager answers.
        waiting = self._waiting(spec).exists()
        found = self._raw_state(spec)
        if found == "active" and waiting:
            # `run` has not become the service yet: it waits for the session, or is about to.
            return WAITING if spec.session and not session.handed_over(self.runtime) else "activating"
        return found

    def _waiting(self, spec: Spec) -> Path:
        """There from the moment it is to be started until `run` becomes the service."""
        return self.runtime / f"{MARK}{spec.name}"

    def _starting(self, spec: Spec) -> None:
        if spec.name != TIMERS:
            session.private(self.runtime)
            self._waiting(spec).touch()

    def _linked(self, spec: Spec, enabled: bool) -> int:
        if enabled:
            return self._put(spec)
        self._forget(spec)
        return 0

    def _written(self) -> int:
        self.ask("reload")
        return 0

    def _begin(self) -> int:
        if not self.ctx.paths.program.exists():
            return 1
        code = self._put(self._timers())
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
        self._quit()  # its manager's commands may be gone already, and it would be in the next one's way

    def begin_session(self, environ: Mapping[str, str]) -> int:
        """What the autostart runs at login."""
        session.hand_over(environ, self.runtime)
        self.ask("session")
        specs = [s for s in self.store.specs().values() if s.session and not s.schedule]
        return max([self._restart(s) for s in specs if self.store.enabled(s.service)], default=0)


class Runit(Native):
    """A folder per service, linked into the folder a per-user runsvdir watches. runit starts what
    ended again after a second, whatever happened; its `finish` script asks `ended` first."""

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

    _place = _watched

    def _made(self) -> bool:
        return (self.store.folder / "runit").exists()

    def _sv(self, verb: str, spec: Spec) -> int:
        return self.ctx.system.quiet(["sv", "-w", "10", verb, str(self._folder(spec))])

    def _up(self, spec: Spec) -> int:
        """Have it started; done as soon as runsv has taken it, whatever becomes of the program: that
        is judged afterwards, as with the other backends. Without `-w`, with which sv waits after
        every verb: it looks now and then until it sees the program run, and may miss one that ends
        at once each time."""
        folder = str(self._folder(spec))
        if self.ctx.system.quiet(["sv", "up", folder]) != 0:
            return 1
        until = time.monotonic() + self.patience
        while True:
            said = self.ctx.system.output(["sv", "status", folder]) or ""
            # Its `ended` file is there when it ran and has ended for good already.
            if said.startswith(("run:", "finish:")) or "want up" in said or self._ends(spec).exists():
                return 0
            if time.monotonic() >= until:
                return 1
            time.sleep(0.1)

    def _ours(self, spec: Spec) -> bool:
        link = self._watched() / spec.name
        return link.is_symlink() and link.readlink() == self._folder(spec)

    _here = _ours

    def _write(self, spec: Spec, always: bool = True) -> int:
        folder, link = self._folder(spec), self._watched() / spec.name
        folder.mkdir(parents=True, exist_ok=True)
        self._ends(spec).unlink(missing_ok=True)
        self._starting(spec)
        self._script(folder / "run", " ".join(quoted(part) for part in self._command(spec)))
        if spec.name != TIMERS:
            words = ("/usr/bin/env", "python3", str(self.ctx.paths.program), "ended", spec.name)
            self._script(folder / "finish", " ".join(quoted(part) for part in words) + ' "$1"')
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
        return self._up(spec)

    @staticmethod
    def _script(path: Path, command: str) -> None:
        path.write_text(f"#!/bin/sh\nexec {command}\n", encoding="utf-8")
        path.chmod(0o755)

    def _ends(self, spec: Spec) -> Path:
        """Where `ended` counts."""
        return self.runtime / f"ended-{spec.name}.json"

    def ended(self, name: str, code: int) -> int:
        """What `finish` runs: whether runit may start the service again, by its own rule. Also run
        after a stop, when nothing is started again anyway."""
        spec = self.store.specs().get(name)
        if spec is None:
            return 1
        rule, now = spec.restart, time.time()
        ends = state.read(self._ends(spec)).get("ends", [])
        ends = [*(end for end in ends if now - rule.within < end <= now), now]
        failed = code != 0 and (rule.when == "no" or len(ends) >= rule.limit)
        state.write(self._ends(spec), {"ends": ends, "failed": failed})
        if failed or (rule.when != "always" and code == 0) or len(ends) >= rule.limit:
            self._waiting(spec).unlink(missing_ok=True)
            self.ctx.system.quiet(["sv", "down", str(self._folder(spec))])
        else:
            self._starting(spec)
        return 0

    def _forget(self, spec: Spec) -> None:
        self._ends(spec).unlink(missing_ok=True)
        if self._ours(spec):
            self._sv("stop", spec)
            with self._saying(spec):
                (self._watched() / spec.name).unlink()
        self._sv("exit", spec)
        shutil.rmtree(self._folder(spec), ignore_errors=True)

    def _begin_service(self, spec: Spec) -> int:
        # After a stop and a start, not sv's restart: `ended` would keep a program down that ends well
        # when it is told to.
        self._ends(spec).unlink(missing_ok=True)
        self._starting(spec)
        return self._up(spec)

    def _stop(self, spec: Spec) -> int:
        return self._sv("stop", spec) if self._ours(spec) else 0

    def _raw_state(self, spec: Spec) -> str:
        said = self.ctx.system.output(["sv", "status", str(self._folder(spec))]) or ""
        if said.startswith("run:"):
            return "active"
        if state.read(self._ends(spec)).get("failed"):
            return "failed"
        return "activating" if "want up" in said or said.startswith("finish:") else "inactive"


class Dinit(Native):
    """A service file per service in ~/.config/dinit.d, enabled through dinitctl."""

    name = "dinit-user"

    def _folder(self) -> Path:
        return self.ctx.paths.config / "dinit.d"

    _place = _folder

    def _made(self) -> bool:
        return (self._folder() / TIMERS).exists()

    def _dinitctl(self, *arguments: str) -> int:
        return self.ctx.system.quiet(["dinitctl", "--user", *arguments])

    def _here(self, spec: Spec) -> bool:
        path = self._folder() / spec.name
        return path.exists() and MADE in path.read_text(encoding="utf-8")

    def _changed(self, spec: Spec) -> None:
        self._put(spec)  # its rules for starting it again are in the file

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
        # What is enabled already it refuses to enable.
        self._starting(spec)
        linked = (self._folder() / "boot.d" / spec.name).is_symlink()
        return self._dinitctl("enable" if always and not linked else "start", spec.name)

    def _forget(self, spec: Spec) -> None:
        path = self._folder() / spec.name
        if self._here(spec):
            for verb in ("disable", "stop", "unload"):
                self._dinitctl(verb, spec.name)
            with self._saying(spec):
                (self._folder() / "boot.d" / spec.name).unlink(missing_ok=True)
                path.unlink()

    def _begin_service(self, spec: Spec) -> int:
        self._starting(spec)
        return self._dinitctl("start", spec.name)

    def _stop(self, spec: Spec) -> int:
        return self._dinitctl("stop", spec.name) if self._here(spec) else 0

    def _raw_state(self, spec: Spec) -> str:
        said = self.ctx.system.output(["dinitctl", "--user", "status", spec.name]) or ""
        if "State: STARTED" in said:
            return "active"
        return "failed" if "terminated" in said else "inactive"


MADE = "# Made by bigscreen-suite; written again at every install."
