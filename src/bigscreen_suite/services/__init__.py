"""What runs the services and timers for this user: one interface, and what can stand behind it
(docs/contracts.md, sections 19 and 20).

    systemd-user     systemd's user manager: the unit files as they have always been
    dinit-user       dinit's user services          } what the desktop starts at login only hands
    runit-user       a per-user runsvdir            } the session over to them
    xdg-supervisor   the desktop's autostart starts `bigscreen-suite supervise`, which does it all
    none             nothing here starts anything

Which one is decided from the probe's facts, never from a distribution's name, and recorded in
install.json; only `install` moves from one to another.
"""

from __future__ import annotations

from collections.abc import Mapping

from .. import probe, state
from .base import Backend
from .native import Dinit, Runit
from .none import Nothing
from .stored import Stored
from .systemd import Systemd
from .xdg import Xdg

BACKENDS: dict[str, type[Backend]] = {b.name: b for b in (Systemd, Dinit, Runit, Xdg, Nothing)}
VARIABLE = "BIGSCREEN_SUITE_SERVICE_BACKEND"


class UnknownBackend(ValueError):
    """BIGSCREEN_SUITE_SERVICE_BACKEND names none of them; exit status 2."""


class NotMeant(ValueError):
    """`install` would take the services from what runs them, and nobody asked for it; exit
    status 2, with nothing changed."""


def choose(facts: Mapping) -> str:
    """The backend for a system with these facts: the first that is there."""
    manager = probe.value(facts, "init.user_manager")
    if manager in ("systemd", None):
        # None: this is a systemd system and its user manager does not answer from here. Nothing
        # else may take over from it, so its commands fail and say so.
        return Systemd.name
    if probe.value(facts, "init.system") == "systemd":
        return Systemd.name  # the same, seen from a shell without systemctl or beside a runsvdir
    if manager == "dinit":
        return Dinit.name
    if manager == "runit" and probe.value(facts, "init.service_dir"):
        return Runit.name
    return Xdg.name if probe.value(facts, "init.autostart") else Nothing.name


def asked(ctx) -> str:
    """The backend the owner named, now or at an earlier install; "" when there is none ("auto"
    takes it back). What the record names wrongly is as good as nothing."""
    name = ctx.system.environ.get(VARIABLE) or _recorded(ctx, "service_backend_asked")
    if name in ("", "auto"):
        return ""
    if name not in BACKENDS:
        raise UnknownBackend(f"{VARIABLE} must be auto or one of {', '.join(BACKENDS)}, not {name}")
    return name


def _recorded(ctx, name: str) -> str:
    """The backend install.json has under `name`; "" for none, and for what is no backend."""
    value = state.part(state.read(ctx.paths.state / "install.json"), name, str)
    return value if value in BACKENDS else ""


def find(ctx) -> Backend:
    """The backend for what this system is now."""
    return BACKENDS[asked(ctx) or choose(ctx.init_facts())](ctx)


def current(ctx) -> Backend:
    """The backend the installation uses: the recorded one, else what `find` says."""
    return previous(ctx) or find(ctx)


def move_command(now: Backend) -> str:
    """The command that moves an installation to `now`."""
    word = Nothing.name if now.name == Nothing.name else "auto"
    return f"{VARIABLE}={word} bigscreen-suite install"


def settle(ctx) -> Backend:
    """The backend for `install`: what an installation has stays, whatever this shell sees. A
    container that shares HOME, su, cron and ssh may not see the service manager that runs it, and
    leaving that one deletes its units. So it is left only when the owner says so now, and for no
    services at all only by that name. Leaving `none` takes nothing away."""
    before, now = previous(ctx), find(ctx)
    if before is None or before.name in (now.name, Nothing.name):
        return now
    said = ctx.system.environ.get(VARIABLE, "")
    if said == now.name or (said == "auto" and now.name != Nothing.name):
        return now
    raise NotMeant(
        f"the services of this installation are run by {before.name}, but from here {now.name} would "
        "run them. Nothing was changed. When this shell only does not see it (a container, su, cron, "
        "ssh), run this again from a terminal in your session; when the system did change: "
        f"{move_command(now)}"
    )


def previous(ctx) -> Backend | None:
    """The backend that an installation here was made with; None without one. Releases before the
    record existed knew systemd only."""
    if name := _recorded(ctx, "service_backend"):
        return BACKENDS[name](ctx)
    systemd = Systemd(ctx)
    return systemd if systemd.created() or systemd.serves() else None


def remove_all(ctx) -> None:
    """Take away what the suite created, under every backend that has something here: a system that
    moved from one to another may hold leftovers."""
    using = ctx.services
    using.remove_suite()
    for backend in (make(ctx) for make in BACKENDS.values()):
        if backend.name != using.name and backend.created():
            backend.remove_suite()


__all__ = [
    "BACKENDS",
    "VARIABLE",
    "Backend",
    "NotMeant",
    "Nothing",
    "Stored",
    "Systemd",
    "UnknownBackend",
    "asked",
    "choose",
    "current",
    "find",
    "move_command",
    "previous",
    "remove_all",
    "settle",
]
