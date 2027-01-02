"""systemd's user manager. The components' installers write their own units and always have; the
suite writes its timer and service from the files in data/, byte for byte what it always wrote."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from ..components import COMPONENTS, Component
from ..paths import SERVICE, TIMER
from ..system import Unit
from .base import Backend


class Systemd(Backend):
    name = "systemd-user"
    updates = "systemd-timer"

    def unit(self, name: str) -> Unit:
        return self.ctx.system.unit(name)

    def enable(self, name: str) -> int:
        return self.ctx.system.systemctl("enable", "--now", name)

    def disable(self, name: str) -> int:
        return self.ctx.system.systemctl("disable", "--now", name)

    def start(self, name: str) -> int:
        wait = () if name.endswith(".timer") else ("--no-block",)
        return self.ctx.system.systemctl("start", *wait, name)

    def stop(self, name: str) -> int:
        return self.ctx.system.systemctl("stop", name)

    def restart(self, name: str) -> int:
        return self.ctx.system.systemctl("restart", name)

    def command(self, verb: str, *names: str) -> str:
        now = " --now" if verb in ("enable", "disable") else ""
        return f"systemctl --user {verb}{now} {' '.join(names)}"

    def logs(self, name: str, lines: int = 0) -> str:
        return f"journalctl --user -u {name}" + (f" -n {lines}" if lines else "")

    def environment(self) -> Mapping[str, str]:
        return {}

    def incomplete(self, component: Component, unfinished: bool = False) -> bool:
        # Its installer writes the units after the release's files.
        return self.unit(component.service).load == "not-found"

    def finish(self, component: Component, auto_update: bool) -> bool:
        """Its units are here: its service is switched on, as its installer does next. No installer
        masks one, so a masked one is somebody's wish."""
        service = self.unit(component.service)
        if service.load == "masked" or (service.enabled and service.active == "active"):
            return True
        self.ctx.out(f"{component.repo}: its first install did not end; its service is switched on now.")
        if self.enable(component.service) == 0:
            return True
        logs = self.logs(component.service, 50)
        self.ctx.out(f"{component.repo}: {component.service} could not be started; see {logs}")
        return False

    def adopt(self, component: Component, auto_update: bool) -> bool:
        return True

    def release(self, component: Component) -> bool:
        return True  # its own uninstaller does that

    def install_suite(self, auto_update: bool) -> bool:
        ctx, units = self.ctx, self.ctx.paths.units
        units.mkdir(parents=True, exist_ok=True)
        (units / TIMER).write_text((ctx.data / TIMER).read_text(encoding="utf-8"), encoding="utf-8")
        service = (ctx.data / f"{SERVICE}.in").read_text(encoding="utf-8")
        (units / SERVICE).write_text(service.replace("@PROGRAM@", str(ctx.paths.program)), encoding="utf-8")
        reloaded = ctx.system.systemctl("daemon-reload") == 0
        if not reloaded:
            ctx.out("Could not reload the user units; retry systemctl --user daemon-reload and the install.")
        action = "enable" if auto_update else "disable"
        changed = ctx.system.systemctl(action, "--now", TIMER) == 0
        if not changed:
            ctx.out(f"{TIMER} could not be {action}d; see: systemctl --user status {TIMER}")
        return reloaded and changed

    def remove_suite(self) -> None:
        self.disable(TIMER)
        for unit in (TIMER, SERVICE):
            (self.ctx.paths.units / unit).unlink(missing_ok=True)
        self.ctx.system.systemctl("daemon-reload")

    def created(self) -> bool:
        return (self.ctx.paths.units / SERVICE).exists()

    def serves(self) -> bool:
        """Whether a component's units are here, installed by itself or with the suite."""
        names = (name for c in COMPONENTS for name in (c.service, c.updater, c.timer))
        return any((self.ctx.paths.units / name).exists() for name in names)

    def _on(self, timer: str, links: list[Path]) -> bool:
        return any(link.name == timer for link in links) or self.unit(timer).enabled

    def leave(self) -> dict[str, bool]:
        """systemd may be gone already, so what was enabled is read from the links it made."""
        units, on = self.ctx.paths.units, {}
        ours = {name for c in COMPONENTS for name in (c.service, c.updater, c.timer)} | {TIMER}
        links = [link for link in units.glob("*.wants/*") if link.is_symlink() and link.name in ours]
        if (units / TIMER).exists():
            on[TIMER] = self._on(TIMER, links)
        for component in COMPONENTS:
            names = (component.service, component.updater, component.timer)
            there = [name for name in names if (units / name).exists()]
            if component.timer in there:
                on[component.timer] = self._on(component.timer, links)
            for name in there:
                self.disable(name)
                (units / name).unlink()
        for link in links:
            if not link.exists():
                link.unlink(missing_ok=True)
        self.remove_suite()
        return on
