"""`bigscreen-suite update` and `uninstall`: both hand the work to each component's own programs."""

from __future__ import annotations

import shutil

from . import selfupdate, state
from .components import select
from .context import Context
from .paths import SERVICE, TIMER


def update(ctx: Context, only: str | None) -> int:
    """Ask each installed component's own updater to run now, then the suite's."""
    code = 0
    for component in select(only):
        if component.installed(ctx.paths) is None:
            continue
        if ctx.system.unit(component.updater).missing:
            ctx.out(f"{component.repo}: {component.updater} is missing; its installer puts it back")
            code = 1
        elif ctx.system.systemctl("start", "--no-block", component.updater) == 0:
            ctx.out(f"{component.repo}: its own updater is running ({component.updater})")
        else:
            ctx.out(f"{component.repo}: {component.updater} could not be started")
            code = 1
    if only is None:
        if (ctx.paths.units / SERVICE).exists():
            started = ctx.system.systemctl("start", "--no-block", SERVICE) == 0
            said = "its updater is running" if started else "its updater could not be started"
            ctx.out(f"bigscreen-suite: {said} ({SERVICE})")
            code = code if started else 1
        else:
            code = max(code, selfupdate.maintain(ctx))
    ctx.out("What each one did: bigscreen-suite status")
    return code


def _remove_suite(ctx: Context) -> None:
    ctx.system.systemctl("disable", "--now", TIMER)
    for unit in (TIMER, SERVICE):
        (ctx.paths.units / unit).unlink(missing_ok=True)
    ctx.system.systemctl("daemon-reload")
    launcher = ctx.paths.launcher
    if launcher.is_symlink() and launcher.readlink() == ctx.paths.program:
        launcher.unlink()
    shutil.rmtree(ctx.paths.suite, ignore_errors=True)
    ctx.out(f"bigscreen-suite: removed ({ctx.paths.suite}, {TIMER})")


def uninstall(ctx: Context, only: str | None) -> int:
    """Run each installed component's own uninstaller; without --only, remove the suite too.

    Settings in ~/.config are kept, as each component's uninstaller keeps them.
    """
    code = 0
    with state.locked(ctx.paths.state):
        for component in reversed(select(only)):
            if component.installed(ctx.paths) is None:
                continue
            if not component.uninstall:
                ctx.out(
                    f"{component.repo} has no uninstaller; to remove it: systemctl --user disable --now "
                    f"{component.service} {component.timer}, then delete {component.data(ctx.paths)} "
                    f"and its units in {ctx.paths.home / '.config/systemd/user'}"
                )
                continue
            script, *args = component.uninstall
            # As its own documentation says: the installer inside the installed release.
            result = ctx.system.script(component.data(ctx.paths) / script, args)
            said = "removed" if result == 0 else f"its uninstaller failed (exit status {result})"
            ctx.out(f"{component.repo}: {said}")
            code = code or (1 if result else 0)
    if only is None:
        _remove_suite(ctx)
    ctx.out("Settings in ~/.config were kept.")
    return code
