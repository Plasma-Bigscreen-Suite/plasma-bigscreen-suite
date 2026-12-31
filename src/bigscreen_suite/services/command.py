"""`bigscreen-suite service VERB NAME`: one service or timer, whatever runs it here. For people, and
for the settings screens, which need not know systemd from the rest (docs/contracts.md, section 20)."""

from __future__ import annotations

import json

from ..components import UsageError
from .base import WAITING
from .native import Native, Runit

VERBS = ("enable", "disable", "start", "stop", "restart", "status", "auto-update")


def command(ctx, verb: str, name: str, value: str | None, as_json: bool) -> int:
    """Exit status 0 done (for `status`: it is active, or waits for somebody to log in), 1 not done,
    3 (`status`) not active, 4 it is not installed. 3 and 4 are what systemctl says too."""
    backend = ctx.services
    if value is not None and verb != "auto-update":
        raise UsageError(f"{verb} takes no {value}")
    if verb == "auto-update":
        if not name.endswith(".timer"):
            raise UsageError("auto-update needs the name of a timer, such as plasma-glance-update.timer")
        unit = backend.unit(name)
        if unit.missing:
            ctx.out(f"{name} is not installed")
            return 4
        if value is None:
            ctx.out("on" if unit.enabled else "off")
            return 0
        verb = "enable" if value == "on" else "disable"
    if verb != "status":
        code = getattr(backend, verb)(name)
        if code:
            ctx.out(f"{name}: could not {verb} it ({backend.name})")
        return 1 if code else 0
    unit = backend.unit(name)
    if as_json:
        about = {"load": unit.load, "active": unit.active, "enabled": unit.enabled, "backend": backend.name}
        ctx.out(json.dumps({"name": name, **about}))
    elif unit.missing:
        ctx.out(f"{name}: not installed")
    else:
        ctx.out(f"{name}: {unit.active}, {unit.file or 'started by its timer'} ({backend.name})")
    if unit.missing:
        return 4
    return 0 if unit.active in ("active", WAITING) else 3


def begin_session(ctx) -> int:
    """What the desktop's autostart runs where runit or dinit has the services."""
    backend = ctx.services
    return backend.begin_session(ctx.system.environ) if isinstance(backend, Native) else 0


def ended(ctx, name: str, code: str) -> int:
    """What runit runs when a service ended: `code` is its exit status, -1 when a signal ended it."""
    backend = ctx.services
    return backend.ended(name, int(code)) if isinstance(backend, Runit) else 0
