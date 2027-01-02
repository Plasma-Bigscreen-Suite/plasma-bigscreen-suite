"""The interface every backend has. Names are the ones systemd's units have always had: a service
is `plasma-glance.service`, the timer of a job `plasma-glance-update.timer`."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

from ..system import Unit

if TYPE_CHECKING:
    from ..components import Component
    from ..context import Context

SETTING = "BIGSCREEN_SERVICE_BACKEND"  # what a component's own scripts are told
MISSING = Unit("not-found", "inactive", "")
# Enabled and as it should be, with nobody logged in: it starts with the next session. Not a failure.
WAITING = "waiting"
SHIPPED = "services.json"  # what a component's installer leaves in its data folder


class Backend:
    """Everything returns an exit status: 0 done, anything else not."""

    name = ""
    updates = ""  # what starts the nightly updates

    def __init__(self, ctx: Context) -> None:
        self.ctx = ctx

    # Services and timers by name.

    def unit(self, name: str) -> Unit:
        """Whether it is installed and enabled, and its state."""
        raise NotImplementedError

    def enable(self, name: str) -> int:
        """Now, and at every login."""
        raise NotImplementedError

    def disable(self, name: str) -> int:
        raise NotImplementedError

    def start(self, name: str) -> int:
        """Without waiting for a job to end."""
        raise NotImplementedError

    def stop(self, name: str) -> int:
        raise NotImplementedError

    def restart(self, name: str) -> int:
        raise NotImplementedError

    # The automatic-update setting (docs/contracts.md, section 20).

    def auto_update_enabled(self, component: Component) -> bool:
        return self.unit(component.timer).enabled

    def set_auto_update(self, component: Component, enabled: bool) -> int:
        return self.enable(component.timer) if enabled else self.disable(component.timer)

    # What to tell a person.

    def command(self, verb: str, *names: str) -> str:
        """The command line that does `verb` (enable, disable, start, restart)."""
        return f"bigscreen-suite service {verb} {' '.join(names)}"

    def logs(self, name: str, lines: int = 0) -> str:
        """The command line that shows its messages."""
        raise NotImplementedError

    # Components.

    def environment(self) -> Mapping[str, str]:
        """What a component's installer and uninstaller are told beside their own settings."""
        return {SETTING: self.name}

    def needs_installer(self, component: Component) -> bool:
        """Whether only the component's own installer can put its services here, when an
        installation moves to this backend."""
        return True

    def incomplete(self, component: Component, unfinished: bool = False) -> bool:
        """Whether only a part of an installation is here, which its own installer has to make whole.
        `unfinished`: its last install failed or was cut off."""
        return unfinished and self.needs_installer(component)

    def finish(self, component: Component, auto_update: bool) -> bool:
        """Give a component whose first install did not end the services that it would have; False
        when that failed."""
        return self.adopt(component, auto_update)

    def adopt(self, component: Component, auto_update: bool) -> bool:
        """Take over the services a component's installer left; False when that failed."""
        raise NotImplementedError

    def release(self, component: Component) -> bool:
        """Stop and forget a component's services, before its uninstaller runs. Returns its
        automatic-update setting, for `adopt` when the uninstaller fails."""
        raise NotImplementedError

    # The suite's own.

    def prepare(self) -> None:
        """Make the backend itself run, before the components are installed."""

    def starts(self) -> str:
        """What install says about when the services start; "" when they do now."""
        return ""

    def install_suite(self, auto_update: bool) -> bool:
        """The suite's nightly run, on or off."""
        raise NotImplementedError

    def remove_suite(self) -> None:
        """Remove what `install_suite` made, and what makes the backend itself run."""
        raise NotImplementedError

    def created(self) -> bool:
        """Whether files that `install_suite` made are here."""
        raise NotImplementedError

    def leave(self) -> dict[str, bool]:
        """Stop, and take away every service of the suite and its components, because another
        backend takes over. Returns the automatic-update setting of each timer."""
        raise NotImplementedError
