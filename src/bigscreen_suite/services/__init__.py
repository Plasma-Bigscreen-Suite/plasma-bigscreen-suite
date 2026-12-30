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


def choose(facts: Mapping) -> str:
    """The backend for a system with these facts: the first that is there."""
    manager = probe.value(facts, "init.user_manager")
    if manager in ("systemd", None):
        # None: this is a systemd system and its user manager does not answer from here. Nothing
        # else may take over from it, so its commands fail and say so.
        return Systemd.name
    if manager == "dinit":
        return Dinit.name
    if manager == "runit" and probe.value(facts, "init.service_dir"):
        return Runit.name
    return Xdg.name if probe.value(facts, "init.autostart") else Nothing.name


def asked(ctx) -> str:
    """The backend the owner named, now or at an earlier install; "" when there is none ("auto"
    takes it back)."""
    name = ctx.system.environ.get(VARIABLE) or _record(ctx).get("service_backend_asked", "")
    if name in ("", "auto"):
        return ""
    if name not in BACKENDS:
        raise UnknownBackend(f"{VARIABLE} must be auto or one of {', '.join(BACKENDS)}, not {name}")
    return name


def _record(ctx) -> dict:
    return state.read(ctx.paths.state / "install.json")


def find(ctx) -> Backend:
    """The backend for what this system is now."""
    return BACKENDS[asked(ctx) or choose(ctx.init_facts())](ctx)


def current(ctx) -> Backend:
    """The backend the installation uses: the recorded one, else what `find` says."""
    name = _record(ctx).get("service_backend")
    return BACKENDS[name](ctx) if name in BACKENDS else find(ctx)


def previous(ctx) -> Backend | None:
    """The backend that an installation here was made with; None without one. Releases before the
    record existed knew systemd only."""
    name = _record(ctx).get("service_backend")
    if name in BACKENDS:
        return BACKENDS[name](ctx)
    systemd = Systemd(ctx)
    return systemd if systemd.created() else None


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
    "Nothing",
    "Stored",
    "Systemd",
    "UnknownBackend",
    "asked",
    "choose",
    "current",
    "find",
    "previous",
    "remove_all",
]
