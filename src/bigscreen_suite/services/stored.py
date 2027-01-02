"""What xdg-supervisor, runit-user and dinit-user have in common: the descriptions and settings in
the suite's own folder (store.py), and the jobs, which bigscreen-suite's supervisor runs."""

from __future__ import annotations

import contextlib
import shutil
import time
from pathlib import Path

from ..components import COMPONENTS, Component
from ..paths import TIMER
from ..system import Unit
from . import control, logs, running, session
from . import spec as specs
from .base import MISSING, SHIPPED, Backend
from .spec import Spec, SpecError
from .store import Store

SETTLE = 3.0  # seconds a service is watched after it was started, for one that ends at once
STARTING = 10  # and at most as many more while it has not started yet


def quoted(text: str) -> str:
    """One word of a command line for sh."""
    return "'" + text.replace("'", "'\\''") + "'"


def exec_word(text: str) -> str:
    """One word of a .desktop file's Exec: quoted, and escaped for the quotes and for the file."""
    for special in ("\\", '"', "`", "$"):
        text = text.replace(special, "\\" + special)
    return '"' + text.replace("\\", "\\\\").replace("%", "%%") + '"'


class Stored(Backend):
    updates = "supervisor"
    settle = SETTLE
    login = ""  # the suite's command the desktop's autostart runs
    patience = 10.0  # seconds a supervisor gets to answer after it was started

    def __init__(self, ctx) -> None:
        super().__init__(ctx)
        self.store = Store(ctx.paths)
        self.runtime = session.runtime(ctx.system.environ, ctx.paths.state)

    # What a backend does for a service (not a job) that has a description.

    def _state(self, spec: Spec) -> str:
        raise NotImplementedError

    def _start(self, spec: Spec) -> int:
        raise NotImplementedError

    def _stop(self, spec: Spec) -> int:
        raise NotImplementedError

    def _restart(self, spec: Spec) -> int:
        raise NotImplementedError

    def _linked(self, spec: Spec, enabled: bool) -> int:
        """Whether it starts at every login; enabling starts it now too."""
        raise NotImplementedError

    def _written(self) -> int:
        """The descriptions changed."""
        raise NotImplementedError

    def _forget(self, spec: Spec) -> None:
        """Remove what the backend itself has of a service."""

    # Names.

    def _find(self, name: str) -> tuple[Spec | None, bool]:
        """(the description, whether `name` is its timer)."""
        base, _, kind = name.rpartition(".")
        spec = self.store.specs().get(base)
        return (None if spec is None or (kind == "timer" and not spec.schedule) else spec), kind == "timer"

    def ask(self, do: str, name: str = "") -> dict | None:
        return control.ask(running.where(self.ctx.paths.state) or self.runtime, do, name)

    def _quit(self) -> bool:
        """End the supervisor and wait until it has; False when none answers."""
        if self.ask("quit") is None:
            return False
        until = time.monotonic() + self.patience * 2
        while running.where(self.ctx.paths.state) or self.ask("status") is not None:
            if time.monotonic() >= until:
                break
            time.sleep(0.1)
        return True

    def _job(self, spec: Spec) -> str:
        tasks = (self.ask("status") or {}).get("tasks", {})
        return tasks.get(spec.name, {}).get("active", "inactive")

    def unit(self, name: str) -> Unit:
        spec, timer = self._find(name)
        if spec is None:
            return MISSING
        if timer:
            enabled = self.store.enabled(name)
            running = enabled and self.ask("status") is not None
            return Unit("loaded", "active" if running else "inactive", "enabled" if enabled else "disabled")
        if spec.schedule:
            return Unit("loaded", self._job(spec), "static")
        return Unit("loaded", self._state(spec), "enabled" if self.store.enabled(name) else "disabled")

    def _refresh(self, name: str) -> None:
        """Read the component's services.json again before its service starts: its own updater has
        just put another release there, with descriptions of its own."""
        for component in COMPONENTS:
            if name in (component.service, component.updater, component.timer):
                with contextlib.suppress(SpecError):
                    self._take(component, specs.shipped(self._shipped(component), component.repo))

    def _shipped(self, component: Component) -> Path:
        return component.data(self.ctx.paths) / SHIPPED

    def _take(self, component: Component, wanted: list[Spec]) -> None:
        """Make the descriptions of a component these; what is enabled stays so."""
        have, names = {spec.name: spec for spec in self._of(component)}, {spec.name for spec in wanted}
        for name, spec in have.items():
            if name not in names:
                self._drop(spec)
        new = [spec for spec in wanted if have.get(spec.name) != spec]
        for spec in new:
            self.store.put(spec)
            if spec.schedule is None and spec.name in have and self.store.enabled(spec.service):
                self._changed(spec)
        if new:
            self._written()

    def _changed(self, spec: Spec) -> None:
        """An enabled service has another description now."""

    def enable(self, name: str) -> int:
        self._refresh(name)
        return self._set(name, True)

    def disable(self, name: str) -> int:
        return self._set(name, False)

    def _set(self, name: str, enabled: bool) -> int:
        spec, timer = self._find(name)
        if spec is None or (spec.schedule and not timer):
            return 1
        self.store.set_enabled(name, enabled)
        return 0 if timer else self._linked(spec, enabled)

    def _service_or_job(self, name: str, do: str, service) -> int:
        spec, timer = self._find(name)
        if spec is None:
            return 1
        if timer:  # it has no state of its own: the supervisor is there or not
            return 0 if self.ask("reload") is not None else 1
        if spec.schedule:
            answer = self.ask(do, spec.name)
            return 0 if answer and answer.get("ok") else 1
        return service(spec)

    def start(self, name: str) -> int:
        self._refresh(name)
        return self._service_or_job(name, "start", self._start)

    def stop(self, name: str) -> int:
        return self._service_or_job(name, "stop", self._stop)

    def restart(self, name: str) -> int:
        self._refresh(name)
        return self._service_or_job(name, "restart", self._restart)

    def logs(self, name: str, lines: int = 0) -> str:
        base = name.rpartition(".")[0]
        return f"tail -n {lines or 50} {logs.path(self.ctx.paths.state, base)}"

    # Components.

    def needs_installer(self, component: Component) -> bool:
        return not self._shipped(component).exists()

    def _of(self, component: Component) -> list[Spec]:
        prefix = f"{component.repo}-"
        return [s for n, s in self.store.specs().items() if n == component.repo or n.startswith(prefix)]

    def adopt(self, component: Component, auto_update: bool) -> bool:
        path = self._shipped(component)
        if not path.exists():
            self.ctx.out(
                f"{component.repo}: this release does not say how to run it without systemd, so nothing "
                f"starts it here ({self.name}); start its program from your session yourself."
            )
            return True
        try:
            wanted = specs.shipped(path, component.repo)
        except SpecError as error:
            self.ctx.out(f"{component.repo}: its services cannot be used: {error}")
            return False
        self._take(component, wanted)
        for spec in wanted:
            if spec.schedule:
                self.store.set_enabled(spec.timer, auto_update)
            else:
                self.store.set_enabled(spec.service, True)
        done = self._written() == 0  # the settings changed too
        services = [spec for spec in wanted if spec.schedule is None]
        # Also one that was running: its program may be another release now.
        done = all([self._linked(spec, True) == 0 and self._restart(spec) == 0 for spec in services]) and done
        failed = self._settled(services)
        for name in failed:
            self.ctx.out(f"{name} does not stay up; see: {self.logs(name)}")
        if not done:
            self.ctx.out(f"{component.repo}: its services could not be started ({self.name})")
        return done and not failed

    def _settled(self, services: list[Spec]) -> list[str]:
        """The services that do not stay up. Each is watched until it has been the same for a moment:
        one that keeps ending is up in between, too."""
        begun = time.monotonic()
        last: dict[str, str] = {}
        since: dict[str, float] = {}
        fell: set[str] = set()
        while True:
            time.sleep(0.1)
            for spec in services:
                name, now = spec.service, self._state(spec)
                if now != last.get(name):
                    if last.get(name) == "active":
                        fell.add(name)
                    last[name], since[name] = now, time.monotonic()
            failed = [name for name, now in last.items() if now == "failed"]
            at = time.monotonic()
            moving = [n for n, now in last.items() if now == "activating" or at - since[n] < self.settle]
            if failed or not moving:
                return failed
            if at - begun >= self.settle + STARTING:
                return [name for name in moving if name in fell]

    def _drop(self, spec: Spec) -> None:
        if spec.schedule is None:
            self._stop(spec)
            self._forget(spec)
        self.store.drop(spec)

    def release(self, component: Component) -> bool:
        automatic = self.auto_update_enabled(component)
        for spec in self._of(component):
            self._drop(spec)
        self._written()
        return automatic

    # The suite's own, and what the desktop starts at login.

    @property
    def entry(self) -> Path:
        return self.ctx.paths.config / "autostart/bigscreen-suite-services.desktop"

    def _write_entry(self) -> None:
        self.entry.parent.mkdir(parents=True, exist_ok=True)
        words = ["/usr/bin/env", "python3", exec_word(str(self.ctx.paths.program)), self.login]
        self.entry.write_text(
            "[Desktop Entry]\nType=Application\nName=Plasma Bigscreen Suite services\n"
            f"Exec={' '.join(words)}\nNoDisplay=true\nX-KDE-autostart-after=panel\n",
            encoding="utf-8",
        )

    def prepare(self) -> None:
        self._write_entry()
        self._begin()

    def install_suite(self, auto_update: bool) -> bool:
        spec = specs.suite(self.ctx.paths.program)
        self.store.put(spec)
        self.store.set_enabled(spec.timer, auto_update)
        self._write_entry()
        done = self._written() == 0 and self._begin() == 0
        if not done:
            self.ctx.out(f"The suite's services could not be started ({self.name}).")
        return done

    def _begin(self) -> int:
        """Make the backend itself run, now if a session does; at the next login in any case."""
        raise NotImplementedError

    def _finish(self) -> None:
        """Undo `_begin`."""
        raise NotImplementedError

    def remove_suite(self) -> None:
        used = running.where(self.ctx.paths.state) or self.runtime
        for spec in self.store.specs().values():
            self._drop(spec)
        self._finish()
        self.entry.unlink(missing_ok=True)
        self.store.remove()
        for folder in {used, self.runtime}:
            shutil.rmtree(folder, ignore_errors=True)

    def created(self) -> bool:
        return self.store.folder.exists() and self.entry.exists() and self._made()

    def _made(self) -> bool:
        """Whether the files in the shared folder are this backend's."""
        return f"{exec_word(str(self.ctx.paths.program))} {self.login}\n" in self.entry.read_text(
            encoding="utf-8"
        )

    def leave(self) -> dict[str, bool]:
        ours = {TIMER, *(component.timer for component in COMPONENTS)}
        on = {
            spec.timer: self.store.enabled(spec.timer)
            for spec in self.store.specs().values()
            if spec.timer in ours and spec.schedule
        }
        self.remove_suite()
        return on

    def starts(self) -> str:
        if session.of_desktop(self.ctx):
            return ""
        return "No Plasma session is running: the services start when you next log in."
