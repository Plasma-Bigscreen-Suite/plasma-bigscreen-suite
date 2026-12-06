"""`bigscreen-suite doctor`: the problems televisions have really had, each with its fix.

It only reads: unit states, file modes, the components' own build records, and the bridge's own
read-only status. Exit status 1 when it finds a problem; warnings alone leave it at 0.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from . import selfupdate, state
from .apps import APPS
from .components import COMPONENTS, Component, remote_root_steps
from .context import Context
from .paths import TIMER
from .versions import VERSION

PROBLEM, WARNING = "problem", "warning"


class Findings(list):
    def add(self, level: str, subject: str, *parts: str) -> None:
        self.append((level, subject, "".join(parts)))


def _timer(ctx: Context, component: Component, found: Findings) -> None:
    timer = ctx.system.unit(component.timer)
    enable = f"systemctl --user enable --now {component.timer}"
    if timer.missing:
        found.add(
            PROBLEM,
            component.repo,
            "its update timer is missing; its installer puts it back: ",
            component.one_line(ctx.versions.organization),
        )
    elif not component.automatic(ctx.paths, timer):
        found.add(
            WARNING,
            component.repo,
            f"automatic updates are off (turned off in {component.settings_app} or with ",
            f"--no-auto-update); to turn them on: {enable}",
        )
    elif not timer.enabled:
        found.add(
            PROBLEM,
            component.repo,
            f"its setting says automatic updates are on but {component.timer} is disabled; fix: {enable}",
        )


def _service(ctx: Context, component: Component, found: Findings) -> str:
    service = component.service
    active = ctx.system.unit(service).active
    if active == "failed":
        found.add(
            PROBLEM,
            component.repo,
            f"{service} has failed; see journalctl --user -u {service} -n 50, ",
            f"then systemctl --user restart {service}",
        )
    elif active != "active":
        found.add(
            WARNING, component.repo, f"{service} is {active}; start it: systemctl --user start {service}"
        )
    return active


def _owned(path: Path, found: Findings, repo: str) -> bool:
    owner = path.stat().st_uid
    if owner != os.getuid():
        found.add(
            PROBLEM,
            repo,
            f"{path} belongs to user id {owner}, not to you (was an installer run with sudo?); ",
            f"fix: sudo chown -R {os.getuid()}:{os.getgid()} {path}",
        )
        return False
    return True


def _permissions(ctx: Context, component: Component, found: Findings) -> None:
    data = component.data(ctx.paths)
    if data.exists():
        _owned(data, found, component.repo)
    config = component.config(ctx.paths)
    if not config.exists() or not _owned(config, found, component.repo):
        return
    if component.private_config and config.stat().st_mode & 0o077:
        found.add(PROBLEM, component.repo, f"{config} can be read by other users; fix: chmod 700 {config}")
    for name in component.secrets:
        secret = config / name
        if secret.exists() and secret.stat().st_mode & 0o077:
            found.add(
                PROBLEM, component.repo, f"{secret} can be read by other users; fix: chmod 600 {secret}"
            )


def runtime_qt(ctx: Context) -> str | None:
    """The Qt version programs run with, from where libQt6Core.so.6 points."""
    for folder in ctx.libdirs:
        library = Path(folder) / "libQt6Core.so.6"
        if library.exists():
            version = library.resolve().name.removeprefix("libQt6Core.so.")
            return version if VERSION.fullmatch(version) else None
    return None


def _number(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _qt(ctx: Context, component: Component, found: Findings) -> None:
    data = component.data(ctx.paths)
    if component.overlay and not (data / component.overlay).exists():
        found.add(
            WARNING,
            component.repo,
            "its overlay is not installed: the release's overlay does not run with this television's Qt ",
            "and could not be built here, so it works by voice without visuals; install cmake, g++ and ",
            "the Qt 6 and LayerShellQt development packages, then run its installer again",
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
            "see journalctl --user -u bigscreen-bridge.service -n 50",
        )
        return
    seen = (status.get("diagnostics") or {}).get("components")
    if not isinstance(seen, dict):
        found.add(
            PROBLEM,
            "bigscreen-bridge",
            "this bridge does not know the components yet; update it: ",
            "systemctl --user start bigscreen-bridge-update.service",
        )
        return
    for component in COMPONENTS:
        if not component.on_bridge or component.key == "bridge" or running.get(component.repo) != "active":
            continue
        if not (seen.get(component.key) or {}).get("present"):
            found.add(
                PROBLEM,
                component.repo,
                f"the bridge does not see it on the session bus although {component.service} runs; ",
                f"restart both: systemctl --user restart {component.service} bigscreen-bridge.service",
            )


def _remote(ctx: Context, found: Findings) -> None:
    """What Bigscreen Remote needs from root, and cec-client; the commands are printed, not run."""
    steps = remote_root_steps(ctx.system)
    if steps:
        found.add(
            PROBLEM,
            "bigscreen-remote",
            "it cannot read the remote or pass keys on until these are run as root: ",
            "; ".join(steps),
        )
    if shutil.which("cec-client", path=ctx.system.environ.get("PATH")) is None:
        found.add(
            WARNING,
            "bigscreen-remote",
            "cec-client is not installed, so volume and waking the television do not work; ",
            "install the cec-utils package",
        )


def _suite(ctx: Context, found: Findings) -> None:
    timer = ctx.system.unit(TIMER)
    if timer.missing:
        found.add(
            PROBLEM, "bigscreen-suite", f"{TIMER} is missing; run the install line again to put it back"
        )
    elif not timer.enabled:
        found.add(
            WARNING,
            "bigscreen-suite",
            f"its own updates are off; to turn them on: systemctl --user enable --now {TIMER}",
        )
    bad = state.read(ctx.paths.state / "update.json").get("bad")
    if bad:
        found.add(WARNING, "bigscreen-suite", f"release {bad[-1]} failed its health check and was not kept")


def diagnose(ctx: Context) -> Findings:
    found = Findings()
    running: dict[str, str] = {}
    for component in COMPONENTS:
        if component.installed(ctx.paths) is None:
            continue
        _timer(ctx, component, found)
        running[component.repo] = _service(ctx, component, found)
        _permissions(ctx, component, found)
        _qt(ctx, component, found)
        if component.key == "remote":
            _remote(ctx, found)
    _bridge(ctx, running, found)
    for app in APPS:
        app.diagnose(ctx, found)
    if selfupdate.installed(ctx) is not None:
        _suite(ctx, found)
    return found


def doctor(ctx: Context) -> int:
    found = diagnose(ctx)
    for level, subject, message in found:
        ctx.out(f"{level}: {subject}: {message}")
    if not found:
        ctx.out("No problems found.")
    return 1 if any(level == PROBLEM for level, _, _ in found) else 0
