"""The suite updating its own command, and its nightly look at the components' update timers.

The pattern is the components': download the new release, check it against SHA256SUMS, stage it
beside the running one, run the staged program's health check, switch `current` in one rename,
check again through `current`, and switch back when that fails. A release that failed is
remembered and never tried again; an older release is never installed.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

from . import __version__, state
from .apps import APPS, FAILED, Bundle
from .components import COMPONENTS
from .context import SUITE_REPO, Context
from .fetch import FetchError, IntegrityError
from .paths import NAME
from .versions import VERSION, newer

BUSY = 75


def program_name(version: str) -> str:
    return f"{NAME}-{version}.pyz"


def installed(ctx: Context) -> str | None:
    """The release `current` points at; None before the first install."""
    target = ctx.paths.current.resolve()
    return target.name if ctx.paths.current.is_symlink() and VERSION.fullmatch(target.name) else None


def _record(ctx: Context) -> Path:
    return ctx.paths.state / "update.json"


def _save(ctx: Context, result: str, **extra) -> None:
    record = state.read(_record(ctx))
    record.update(checked=state.now(), result=result, **extra)
    state.write(_record(ctx), record)
    ctx.out(f"bigscreen-suite: {result}")


def healthy(ctx: Context, program: Path, version: str) -> bool:
    """Whether `program health` answers with `version` . It loads every module, the tested set
    and what the release knows about systems."""
    out = ctx.system.output([ctx.python, str(program), "health"])
    return out is not None and out.strip() == version


def _switch(ctx: Context, target: Path) -> None:
    link = ctx.paths.current.with_name("current.new")
    link.unlink(missing_ok=True)
    link.symlink_to(target)
    os.replace(link, ctx.paths.current)


def place(ctx: Context, source: Path, version: str) -> bool:
    """Install the checked program `source` as release `version` and switch to it.

    Returns False, with the previous release still in use, when the staged or the switched program
    fails its health check.
    """
    releases = ctx.paths.releases
    final = releases / version
    previous = ctx.paths.current.resolve() if ctx.paths.current.is_symlink() else None
    if previous != final:
        staging = releases / f"{version}.new"
        shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir(parents=True)
        program = staging / f"{NAME}.pyz"
        shutil.copyfile(source, program)
        program.chmod(0o755)
        if not healthy(ctx, program, version):
            shutil.rmtree(staging)
            ctx.out(f"bigscreen-suite {version} failed its health check before the switch; nothing changed")
            return False
        shutil.rmtree(final, ignore_errors=True)
        staging.rename(final)
        _switch(ctx, final)
    if not healthy(ctx, ctx.paths.program, version):
        if previous is not None and previous != final:
            _switch(ctx, previous)
            ctx.out(f"bigscreen-suite {version} failed its health check; switched back to {previous.name}")
        else:
            ctx.out(f"bigscreen-suite {version} failed its health check")
        return False
    ctx.paths.bin.mkdir(parents=True, exist_ok=True)
    launcher = ctx.paths.launcher
    try:
        launcher.symlink_to(ctx.paths.program)
    except FileExistsError:
        if not launcher.is_symlink() or launcher.readlink() != ctx.paths.program:
            ctx.out(f"{launcher} exists and is not the suite's link; left as it is")
    for folder in releases.iterdir():
        if folder not in (final, previous):
            shutil.rmtree(folder, ignore_errors=True)
    return True


def self_update(ctx: Context) -> int:
    """Move the suite's command to its latest release; exit status 0, 1 (failed) or 3 (integrity)."""
    have = installed(ctx) or __version__
    bad = list(state.read(_record(ctx)).get("bad") or [])
    try:
        tag = ctx.fetcher.latest_tag(ctx.releases(SUITE_REPO))
    except FetchError as error:
        _save(ctx, f"could not look for a new release: {error}")
        return 1
    version = tag[1:]
    if not newer(version, have):
        _save(ctx, f"up to date ({have})")
        return 0
    if version in bad:
        _save(ctx, f"{version} failed before and is skipped; staying on {have}")
        return 0
    downloads = ctx.paths.suite / "download"
    downloads.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=downloads) as folder:
        try:
            name = program_name(version)
            files = ctx.fetcher.verified(ctx.releases(SUITE_REPO), tag, [name], Path(folder))
        except IntegrityError as error:
            _save(ctx, f"refused {version}: {error}")
            return 3
        except FetchError as error:
            _save(ctx, f"could not download {version}: {error}")
            return 1
        if place(ctx, files[name], version):
            _save(ctx, f"updated from {have} to {version}")
            return 0
    _save(ctx, f"{version} failed its health check; staying on {have}", bad=[*bad, version])
    return 1


def check_timers(ctx: Context) -> list[dict]:
    """Each installed component's update timer, against that component's own setting.

    A timer that is off because the person turned it off (in the component's settings, or with
    --no-auto-update) is left off. One whose setting says on but that is not enabled (the bridge
    keeps that setting in its config) is enabled; one that is enabled but not running is started.
    A missing timer cannot be repaired from here: the component's own installer puts it back.
    """
    findings = []
    for component in COMPONENTS:
        if component.installed(ctx.paths) is None:
            continue
        timer = ctx.system.unit(component.timer)
        if timer.load == "unknown":
            found, action = "unknown", "systemctl --user could not be asked"
        elif timer.missing:
            found = "missing"
            line = component.one_line(ctx.versions.organization)
            action = f"its update timer is not installed; its installer puts it back: {line}"
        elif not component.automatic(ctx.paths, timer):
            found, action = "off", f"turned off in {component.settings_app}; left off"
        elif not timer.enabled:
            ok = ctx.system.systemctl("enable", "--now", component.timer) == 0
            found = "enabled" if ok else "off"
            action = (
                "its setting says on, so it was enabled"
                if ok
                else "its setting says on, but enabling it failed"
            )
        elif timer.active != "active":
            ok = ctx.system.systemctl("start", component.timer) == 0
            found = "on" if ok else "stopped"
            action = "it was enabled but not running, so it was started" if ok else "starting it failed"
        else:
            found, action = "on", "nothing to do"
        findings.append(
            {"component": component.repo, "timer": component.timer, "found": found, "action": action}
        )
        ctx.out(f"{component.timer}: {found}: {action}")
    state.write(ctx.paths.state / "timers.json", {"checked": state.now(), "timers": findings})
    return findings


def follow_apps(ctx: Context) -> int:
    """Move each installed bundle (Stremio TV, Flimmer) to the release the suite has tested, unless
    automatic updates were turned off at install. Exit status 1 when one failed."""
    if state.read(ctx.paths.state / "install.json").get("auto_update") is not True:
        return 0
    results = [app.follow(ctx) for app in APPS if isinstance(app, Bundle)]
    return 1 if FAILED in results else 0


def maintain(ctx: Context) -> int:
    """What bigscreen-suite-update.service runs: update the suite, check the timers, then move the
    applications the suite updates to their tested releases."""
    try:
        with ctx.locked():
            code = self_update(ctx)
            check_timers(ctx)
            return max(code, follow_apps(ctx))
    except state.Busy as busy:
        _save(ctx, f"waiting: {busy}; tried again in 10 minutes")
        return BUSY
