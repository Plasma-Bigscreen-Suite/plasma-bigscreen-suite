"""`bigscreen-suite status`: what is installed, running and updating, read from each component."""

from __future__ import annotations

import json

from . import __version__, selfupdate, state
from .components import COMPONENTS
from .context import Context
from .paths import TIMER


def _updates(unit, automatic: bool) -> str:
    if unit.load == "unknown":
        return "unknown"
    if unit.missing:
        return "missing"
    if not automatic:
        return "off"
    return "on" if unit.enabled else "off (setting on)"


def collect(ctx: Context) -> dict:
    rows = []
    for component in COMPONENTS:
        have = component.installed(ctx.paths)
        pin = ctx.versions.repositories[component.repo].version
        row = {"component": component.repo, "installed": have, "tested": pin}
        if have is not None:
            timer = ctx.system.unit(component.timer)
            last = component.last_update(ctx.paths)
            row.update(
                service=ctx.system.unit(component.service).active,
                updates=_updates(timer, component.automatic(ctx.paths, timer)),
                checked=last.checked,
                result=last.result,
                staged=f"{last.staged} ({last.reason})" if last.staged and last.reason else last.staged,
            )
        rows.append(row)
    record = state.read(ctx.paths.state / "update.json")
    timer = ctx.system.unit(TIMER)
    suite = {
        "installed": selfupdate.installed(ctx) or __version__,
        "updates": _updates(timer, timer.enabled),
        "checked": record.get("checked", ""),
        "result": record.get("result", ""),
        "timers": state.read(ctx.paths.state / "timers.json").get("timers", []),
    }
    integration = ctx.versions.repositories.get("ha-bigscreen-bridge")
    return {
        "suite": suite,
        "components": rows,
        "integration": {"tested": integration.version if integration else None, "installed_through": "HACS"},
    }


def status(ctx: Context, as_json: bool) -> int:
    report = collect(ctx)
    if as_json:
        ctx.out(json.dumps(report, indent=2))
        return 0
    suite = report["suite"]
    ctx.out(f"Plasma Bigscreen Suite {suite['installed']}: updates {suite['updates']} ({TIMER})")
    if suite["checked"]:
        ctx.out(f"  last run {suite['checked']}: {suite['result']}")
    for row in report["components"]:
        if row["installed"] is None:
            ctx.out(f"{row['component']}: not installed (tested release {row['tested']})")
            continue
        ctx.out(
            f"{row['component']} {row['installed']} (tested {row['tested']}): service {row['service']}, "
            f"updates {row['updates']}"
        )
        if row["checked"] or row["result"]:
            ctx.out(f"  last update {row['checked'] or '(time not recorded)'}: {row['result'] or '-'}")
        if row["staged"]:
            ctx.out(f"  staged: {row['staged']}")
    tested = report["integration"]["tested"]
    ctx.out(f"ha-bigscreen-bridge: installed in Home Assistant through HACS (tested release {tested})")
    return 0
