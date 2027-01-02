"""`bigscreen-suite update` and `uninstall`: both hand the work to each component's own programs."""

from __future__ import annotations

import shutil

from . import advice, bigscreen_ui, selfupdate, services, state
from .apps import APPS
from .context import Context
from .paths import SERVICE, TIMER
from .selection import Selection, choose


def update(ctx: Context, only: str | None) -> int:
    """Ask each installed component's own updater to run now, then the suite's; each installed
    application is updated its own way."""
    code = 0
    chosen = choose(only) if only else Selection(choose().components, list(APPS))
    with ctx.locked():
        for component in chosen.components:
            if component.installed(ctx.paths) is None:
                continue
            if advice.refused(ctx, component.repo, component.repo, True):
                code = 1 if component.repo in chosen.named else code
            elif ctx.services.unit(component.updater).missing:
                ctx.out(f"{component.repo}: {component.updater} is missing; its installer puts it back")
                code = 1
            elif ctx.services.start(component.updater) == 0:
                ctx.out(f"{component.repo}: its own updater is running ({component.updater})")
            else:
                ctx.out(f"{component.repo}: {component.updater} could not be started")
                code = 1
        for app in chosen.apps:
            if app.installed(ctx) is None:
                continue
            if advice.refused(ctx, app.repo, app.key, True):
                code = 1 if app.repo in chosen.named else code
            else:
                code = max(code, app.update(ctx))
    if only is None:
        if ctx.services.created():
            started = ctx.services.start(SERVICE) == 0
            said = "its updater is running" if started else "its updater could not be started"
            ctx.out(f"bigscreen-suite: {said} ({SERVICE})")
            code = code if started else 1
        else:
            code = max(code, selfupdate.maintain(ctx))
    ctx.out("What each one did: bigscreen-suite status")
    return code


def _remove_suite(ctx: Context) -> None:
    services.remove_all(ctx)
    launcher = ctx.paths.launcher
    if launcher.is_symlink() and launcher.readlink() == ctx.paths.program:
        launcher.unlink()
    # A private build of KDE Bigscreen UI there is the owner's, not the suite's: it is kept.
    library = bigscreen_ui.prefix(ctx)
    if library.is_dir():
        for path in ctx.paths.suite.iterdir():
            if path == library:
                continue
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path, ignore_errors=True)
            else:
                path.unlink()
        ctx.out(f"bigscreen-suite: removed ({ctx.paths.suite}, {TIMER}); kept your build of KDE Bigscreen UI")
        ctx.out(f"  in {library}; remove it yourself if no screen needs it: rm -rf {library}")
        return
    shutil.rmtree(ctx.paths.suite, ignore_errors=True)
    ctx.out(f"bigscreen-suite: removed ({ctx.paths.suite}, {TIMER})")


def uninstall(ctx: Context, only: str | None) -> int:
    """Run each installed component's own uninstaller and remove the chosen applications; without
    --only, the applications the suite installed and the suite itself too.

    Settings in ~/.config are kept, as each component's uninstaller keeps them; so is each
    application's data in ~/.var/app.
    """
    code = 0
    with ctx.locked():
        record = state.read(ctx.paths.state / "install.json")
        ours = state.part(record, "apps", list)
        chosen = choose(only) if only else Selection(choose().components, [a for a in APPS if a.key in ours])
        for app in reversed(chosen.apps):
            if app.installed(ctx) is None:
                continue
            if app.uninstall(ctx):
                code = 1
                continue
            if app.key in ours:
                ours.remove(app.key)
        state.write(ctx.paths.state / "install.json", {**record, "apps": ours})
        for component in reversed(chosen.components):
            if component.installed(ctx.paths) is None:
                continue
            script = component.data(ctx.paths) / component.uninstall[0] if component.uninstall else None
            if script is None or not script.exists():
                stop = ctx.services.command("disable", component.service, component.timer)
                units = f" and its units in {ctx.paths.home / '.config/systemd/user'}"
                if ctx.services.name != services.Systemd.name:
                    ctx.services.release(component)
                    stop, units = "its services are gone already", ""
                ctx.out(
                    f"{component.repo} has no uninstaller; to remove it: {stop}, then delete "
                    f"{component.data(ctx.paths)}{units}"
                )
                continue
            automatic = ctx.services.release(component)
            # As its own documentation says: the installer inside the installed release.
            result = ctx.system.script(script, list(component.uninstall[1:]), ctx.services.environment())
            if result:
                ctx.services.adopt(component, automatic)
            said = "removed" if result == 0 else f"its uninstaller failed (exit status {result})"
            ctx.out(f"{component.repo}: {said}")
            code = code or (1 if result else 0)
    if only is None and code == 0:
        _remove_suite(ctx)
    ctx.out("Settings in ~/.config (and the applications' data in ~/.var/app) were kept.")
    return code
