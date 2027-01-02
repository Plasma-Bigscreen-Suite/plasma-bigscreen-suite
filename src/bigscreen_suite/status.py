"""`bigscreen-suite status`: what is installed, running and updating, read from each component."""

from __future__ import annotations

import json

from . import __version__, selfupdate, state
from .apps import APPS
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
    verdicts = state.part(state.read(ctx.paths.state / "install.json"), "verdicts", dict)
    for component in COMPONENTS:
        have = component.installed(ctx.paths)
        pin = ctx.versions.repositories[component.repo].version
        row = {"component": component.repo, "installed": have, "tested": pin}
        if have is not None:
            timer = ctx.services.unit(component.timer)
            last = component.last_update(ctx.paths)
            row.update(
                service=ctx.services.unit(component.service).active,
                updates=_updates(timer, component.automatic(ctx.paths, timer)),
                checked=last.checked,
                result=last.result,
                staged=f"{last.staged} ({last.reason})" if last.staged and last.reason else last.staged,
            )
            row["verdict"] = state.part(verdicts, component.repo, dict).get("state")  # at the last install
        rows.append(row)
    record = state.read(ctx.paths.state / "update.json")
    timer = ctx.services.unit(TIMER)
    suite = {
        "installed": selfupdate.installed(ctx) or __version__,
        "updates": _updates(timer, timer.enabled),
        "service_backend": ctx.services.name,
        "checked": record.get("checked", ""),
        "result": record.get("result", ""),
        "timers": state.read(ctx.paths.state / "timers.json").get("timers", []),
    }
    return {
        "suite": suite,
        "components": rows,
        "apps": [app.report(ctx) for app in APPS],
        "integration": _integration(ctx, rows),
    }


def _integration(ctx: Context, rows: list[dict]) -> dict:
    """What the bridge says about Home Assistant: it does not report the integration's version,
    only how many clients are paired and which paired last."""
    integration = ctx.versions.repositories.get("ha-bigscreen-bridge")
    found = {
        "tested": integration.version if integration else None,
        "installed_through": "HACS",
        "version": None,
        "paired_clients": None,
        "last_paired": None,
    }
    if any(row["component"] == "bigscreen-bridge" and row.get("service") == "active" for row in rows):
        status = ctx.system.bridge_status() or {}
        pairing = (status.get("diagnostics") or {}).get("pairing")
        if isinstance(pairing, dict):
            found["paired_clients"] = pairing.get("paired_clients")
            found["last_paired"] = pairing.get("last_paired_name")
    return found


def _app_line(row: dict) -> list[str]:
    if row["installed"] is None:
        tested = f"tested release {row['tested']}" if row["tested"] else "no release pinned"
        lines = [f"{row['app']}: not installed ({tested})"]
    else:
        lines = [f"{row['app']} {row['installed']} (tested {row['tested'] or '-'})"]
    if "flathub" in row:
        flathub = row["flathub"] or "not installed for the whole system"
        lines.append(f"  Flathub's VacuumTube: {flathub}; update timer {row['timer']}")
        if row["refused"]:
            lines.append(
                f"  Bigscreen Bridge {row['refused']} is made for another VacuumTube version, so it is "
                "not built; Flathub's VacuumTube runs unchanged until Flathub ships that version"
            )
    lines.append(f"  updates: {row['updates']}")
    if row.get("note"):
        lines.append(f"  {row['note']}")
    return lines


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
    for row in report["apps"]:
        for line in _app_line(row):
            ctx.out(line)
    integration = report["integration"]
    ctx.out(
        "ha-bigscreen-bridge: installed in Home Assistant through HACS "
        f"(tested release {integration['tested']}); the bridge does not report its version"
    )
    if integration["paired_clients"] is not None:
        last = f", last {integration['last_paired']}" if integration["last_paired"] else ""
        ctx.out(f"  the bridge has {integration['paired_clients']} paired client(s){last}")
    return 0
