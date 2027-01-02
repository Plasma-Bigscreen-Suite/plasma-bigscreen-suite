"""`bigscreen-suite doctor`: the problems televisions have really had, each with its fix.

It only reads: unit states, file modes, the components' own build records, and the bridge's own
read-only status. Exit status 1 when it finds a problem; warnings alone leave it at 0.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from . import advice, bigscreen_ui, probe, selfupdate, services, state
from .apps import APPS
from .components import COMPONENTS, Component, remote_root_steps
from .context import Context, runtime_qt
from .findings import PROBLEM, WARNING, Findings
from .paths import TIMER
from .services import Nothing
from .services.base import WAITING
from .versions import VERSION, newer


def _timer(ctx: Context, component: Component, found: Findings) -> None:
    timer = ctx.services.unit(component.timer)
    enable = ctx.services.command("enable", component.timer)
    if timer.missing:
        found.add(
            PROBLEM,
            component.repo,
            "its update timer is missing; its installer puts it back: ",
            component.one_line(ctx.versions.organization),
            code="update.timer-missing",
        )
    elif not component.automatic(ctx.paths, timer):
        found.add(
            WARNING,
            component.repo,
            f"automatic updates are off (turned off in {component.settings_app} or with ",
            f"--no-auto-update); to turn them on: {enable}",
            code="update.off",
            kind="command",
            fix=[enable],
        )
    elif not timer.enabled:
        found.add(
            PROBLEM,
            component.repo,
            f"its setting says automatic updates are on but {component.timer} is disabled; fix: {enable}",
            code="update.timer-disabled",
            kind="command",
            fix=[enable],
        )


def _left_over(ctx: Context, component: Component, found: Findings) -> None:
    """What an install that failed or was killed left: files, and no service."""
    have, pin = component.installed(ctx.paths), ctx.versions.repositories[component.repo].version
    again = f"bigscreen-suite install --only {component.key}"
    if VERSION.fullmatch(str(have)) and newer(str(have), pin):
        again = component.one_line(ctx.versions.organization)  # the suite installs no older release
    found.add(
        PROBLEM,
        component.repo,
        f"its files are here but {component.service} is not: its installation did not end; ",
        f"run it again: {again}",
        code="service.missing",
        kind="command",
        fix=[again],
    )


def _service(ctx: Context, component: Component, found: Findings) -> str:
    service = component.service
    unit = ctx.services.unit(service)
    active = unit.active
    start, restart, enable = (ctx.services.command(verb, service) for verb in ("start", "restart", "enable"))
    if active == "failed":
        found.add(
            PROBLEM,
            component.repo,
            f"{service} has failed; see {ctx.services.logs(service, 50)}, ",
            f"then {restart}",
            code="service.failed",
            kind="command",
            fix=[restart],
        )
    elif unit.off:
        fix = [f"systemctl --user unmask {service}", enable] if unit.load == "masked" else [enable]
        found.add(
            WARNING,
            component.repo,
            f"{service} is switched off, so it does not start when you log in (now it is {active}); ",
            f"to switch it on: {' && '.join(fix)}",
            code="service.disabled",
            kind="command",
            fix=fix,
        )
    elif active not in ("active", WAITING):
        found.add(
            WARNING,
            component.repo,
            f"{service} is {active}; start it: {start}",
            code="service.not-running",
            kind="command",
            fix=[start],
        )
    return active


def _owned(ctx: Context, path: Path, found: Findings, repo: str) -> bool:
    owner = path.stat().st_uid
    if owner != os.getuid():
        chown = ctx.guide().root(f"chown -R {os.getuid()}:{os.getgid()} {path}")
        found.add(
            PROBLEM,
            repo,
            f"{path} belongs to user id {owner}, not to you (was an installer run with sudo?); ",
            f"fix: {chown}",
            code="files.wrong-owner",
            kind="command",
            fix=[chown],
        )
        return False
    return True


def _permissions(ctx: Context, component: Component, found: Findings) -> None:
    data = component.data(ctx.paths)
    if data.exists():
        _owned(ctx, data, found, component.repo)
    config = component.config(ctx.paths)
    if not config.exists() or not _owned(ctx, config, found, component.repo):
        return
    if component.private_config and config.stat().st_mode & 0o077:
        found.add(
            PROBLEM,
            component.repo,
            f"{config} can be read by other users; fix: chmod 700 {config}",
            code="files.too-open",
            kind="command",
            fix=[f"chmod 700 {config}"],
        )
    for name in component.secrets:
        secret = config / name
        if secret.exists() and secret.stat().st_mode & 0o077:
            found.add(
                PROBLEM,
                component.repo,
                f"{secret} can be read by other users; fix: chmod 600 {secret}",
                code="files.too-open",
                kind="command",
                fix=[f"chmod 600 {secret}"],
            )


def _number(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _qt(ctx: Context, component: Component, found: Findings) -> None:
    data = component.data(ctx.paths)
    if component.overlay and not (data / component.overlay).exists():
        # Its installer does nothing for a release that is installed already.
        only = f"--only {component.key}"
        fix = [f"bigscreen-suite uninstall {only} && bigscreen-suite install {only}"]
        after = ""
        if ctx.services.unit(component.timer).off:
            fix.append(ctx.services.command("disable", component.timer))
            after = f"; that switches its updates on, so then: {fix[1]}"
        found.add(
            WARNING,
            component.repo,
            "its overlay is not installed: the release's overlay does not run with this television's Qt ",
            "and could not be built here, so it works by voice without visuals; install cmake, g++ and ",
            "the Qt 6 and LayerShellQt development packages, then remove it and install it again (its ",
            f"settings stay): {fix[0]}{after}",
            code="binary.no-overlay",
            feature="visuals",
            kind="build",
            fix=fix,
        )
    info_file = data / component.build_info
    if not component.build_info or not info_file.exists():
        return
    lines = info_file.read_text(encoding="utf-8", errors="replace").splitlines()
    needed = dict(line.split("=", 1) for line in lines if "=" in line).get("qt", "")
    have = runtime_qt(ctx)
    if VERSION.fullmatch(needed) and have and _number(have) < _number(needed):
        found.add(
            PROBLEM,
            component.repo,
            f"its programs were built for Qt {needed} but this television has Qt {have}; run its ",
            "installer again, which then builds it here from source (it names the packages that needs): ",
            component.one_line(ctx.versions.organization),
            code="qt.older-than-build",
            found=have,
            wanted=needed,
            kind="build",
        )


def _bridge(ctx: Context, running: dict[str, str], found: Findings) -> None:
    if running.get("bigscreen-bridge") != "active":
        return
    status = ctx.system.bridge_status()
    if status is None:
        found.add(
            PROBLEM,
            "bigscreen-bridge",
            "its status cannot be read on the session bus (org.bigscreen.Bridge); ",
            f"see {ctx.services.logs('bigscreen-bridge.service', 50)}",
            code="bridge.no-answer",
        )
        return
    seen = (status.get("diagnostics") or {}).get("components")
    if not isinstance(seen, dict):
        update = ctx.services.command("start", "bigscreen-bridge-update.service")
        found.add(
            PROBLEM,
            "bigscreen-bridge",
            "this bridge does not know the components yet; update it: ",
            update,
            code="bridge.too-old",
            kind="command",
            fix=[update],
        )
        return
    for component in COMPONENTS:
        if not component.on_bridge or component.key == "bridge" or running.get(component.repo) != "active":
            continue
        if not (seen.get(component.key) or {}).get("present"):
            restart = ctx.services.command("restart", component.service, "bigscreen-bridge.service")
            found.add(
                PROBLEM,
                component.repo,
                f"the bridge does not see it on the session bus although {component.service} runs; ",
                f"restart both: {restart}",
                code="bridge.component-unseen",
                kind="command",
                fix=[restart],
            )


def _remote(ctx: Context, found: Findings) -> None:
    """What Bigscreen Remote needs from root, and cec-client; the commands are printed, not run."""
    steps = remote_root_steps(ctx.system, ctx.guide())
    if steps:
        found.add(
            PROBLEM,
            "bigscreen-remote",
            "it cannot read the remote or pass keys on until these are run as root: ",
            "; ".join(steps),
            code="input.uinput-denied",
            kind="root-step",
            fix=steps,
        )
    if shutil.which("cec-client", path=ctx.system.environ.get("PATH")) is None:
        found.add(
            WARNING,
            "bigscreen-remote",
            "cec-client is not installed, so volume and waking the television do not work; ",
            ctx.guide().package("cec-client"),
            code="cec.no-client",
            feature="cec",
            kind="package",
            fix=ctx.guide().packages(["cec-client"]),
        )


def _suite(ctx: Context, found: Findings) -> None:
    timer = ctx.services.unit(TIMER)
    enable = ctx.services.command("enable", TIMER)
    if ctx.services.name == Nothing.name:
        pass  # said once, in _backend
    elif timer.missing:
        found.add(
            PROBLEM,
            "bigscreen-suite",
            f"{TIMER} is missing; run the install line again to put it back",
            code="update.timer-missing",
        )
    elif not timer.enabled:
        found.add(
            WARNING,
            "bigscreen-suite",
            f"its own updates are off; to turn them on: {enable}",
            code="update.off",
            kind="command",
            fix=[enable],
        )
    bad = state.part(state.read(ctx.paths.state / "update.json"), "bad", list)
    if bad:
        found.add(
            WARNING,
            "bigscreen-suite",
            f"release {bad[-1]} failed its health check and was not kept",
            code="update.failed-health-check",
        )


def _backend(ctx: Context, found: Findings) -> None:
    """Whether what the services were installed for is still what this system has."""
    if ctx.services.name == Nothing.name:
        found.add(
            WARNING,
            "bigscreen-suite",
            "nothing here starts services or nightly updates for you: no user service manager answers and ",
            "no Plasma session was found; start each component's program from your session, and update ",
            "with bigscreen-suite update",
            code="service.no-backend",
        )
        return
    now = services.find(ctx)
    if now.name != ctx.services.name:
        move = services.move_command(now)
        found.add(
            WARNING,
            "bigscreen-suite",
            f"its services were installed for {ctx.services.name} and from here {now.name} would run ",
            f"them; when the system changed, run: {move}",
            code="service.backend-changed",
            found=now.name,
            wanted=ctx.services.name,
            kind="command",
            fix=[move],
        )


def diagnose(ctx: Context) -> Findings:
    found = Findings()
    if selfupdate.installed(ctx) is not None:
        _backend(ctx, found)
    running: dict[str, str] = {}
    installed = [c for c in COMPONENTS if c.installed(ctx.paths) is not None]
    for component in installed:
        if ctx.services.name != Nothing.name and ctx.services.incomplete(component):
            _left_over(ctx, component, found)
        elif ctx.services.name != Nothing.name:
            _timer(ctx, component, found)
            running[component.repo] = _service(ctx, component, found)
        _permissions(ctx, component, found)
        _qt(ctx, component, found)
        if component.key == "remote":
            _remote(ctx, found)
        with ctx.guarded():
            advice.explain(ctx, component.repo, advice.verdict(ctx, component.repo, True), found)
        with ctx.guarded():
            advice.programs(ctx, component.repo, component.data(ctx.paths) / "current/bin", found)
    _bridge(ctx, running, found)
    bigscreen_ui.diagnose(ctx, installed, found)
    for app in APPS:
        app.diagnose(ctx, found)
        if app.installed(ctx) is not None:
            with ctx.guarded():
                advice.explain(ctx, app.key, advice.verdict(ctx, app.repo, True), found)
    if selfupdate.installed(ctx) is not None:
        _suite(ctx, found)
    advice.faults(ctx, found)
    return found


# The facts a person is asked for first when something does not work.
PLATFORM = (
    "session.state",
    "qt.runtime_version",
    "kde.plasma.version",
    "kde.kf6.version",
    "libc.kind",
    "libc.version",
    "cpu.machine",
    "init.system",
    "init.user_manager",
    "packaging.primary",
    "packaging.system_kind",
)


def report(ctx: Context, found: Findings) -> dict:
    """`doctor --json` (docs/contracts.md, section 16): the findings, and what this system can do
    for every component and application, installed or not."""
    components = {}
    for item in (*COMPONENTS, *APPS):
        have = item.installed(ctx.paths) if isinstance(item, Component) else item.installed(ctx)
        judged = advice.judge(ctx, item.repo, have is not None)
        components[item.repo] = {
            "installed": have,
            "state": judged.state,
            "unmet": [unmet.code for unmet in judged.unmet],
            "limited": [lost.feature for lost in judged.limited],
            "root_steps": [step.code for step in judged.steps],
            "assumed": list(judged.assumed),
            "plan": dict(judged.plan),
        }
    return {
        "schema": 1,
        "enforced": ctx.enforce,
        "findings": [finding.as_json() for finding in found],
        "components": components,
        "platform": {name: probe.lookup(ctx.facts(), name) for name in PLATFORM},
    }


def _platform(ctx: Context) -> None:
    ctx.out("Platform:")
    for name in PLATFORM:
        fact = probe.lookup(ctx.facts(), name)
        said = "unknown" if fact["value"] is None else fact["value"]
        about = [fact["confidence"]] if fact["confidence"] == probe.AMBIGUOUS else []
        about += [f"not {other}" for other in fact["alternatives"]] + ([fact["note"]] if fact["note"] else [])
        ctx.out(f"  {name}: {said}" + (f"  ({'; '.join(about)})" if about else ""))


def doctor(ctx: Context, as_json: bool = False, verbose: bool = False) -> int:
    ctx.facts()  # a wrong stand-in for them is said at once (probe.ProbeError)
    found = diagnose(ctx)
    if as_json:
        ctx.out(json.dumps(report(ctx, found), indent=2))
    else:
        if verbose:
            _platform(ctx)
        advice.tell(ctx, found)
        if not found:
            ctx.out("No problems found.")
    return 1 if any(finding.level == PROBLEM for finding in found) else 0
