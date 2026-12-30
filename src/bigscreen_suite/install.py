"""`bigscreen-suite install`: each component through its own released installer, each chosen
application its own documented way, then the suite.

For every chosen component the release named in the tested set is used: its installer asset is
downloaded, checked against the hash recorded in versions.toml and against the release's
SHA256SUMS, and only then run, with no terminal input. A component that is already at that release
or newer is left alone: its own updater keeps it current. One failure does not stop the others.
What needs root is printed, never run; such a component or application is reported as waiting
for those steps, which is not a failure (exit status 1 is for failures only).
"""

from __future__ import annotations

import getpass
import tempfile
from pathlib import Path

from . import __version__, advice, apps, bigscreen_ui, selfupdate, state
from .components import COMPONENTS, Component, remote_root_steps
from .context import Context
from .fetch import FetchError, IntegrityError
from .findings import Findings
from .paths import SERVICE, TIMER
from .selection import Selection, choose
from .versions import newer


def plan(ctx: Context, chosen: Selection, auto_update: bool) -> None:
    pins = ctx.versions.repositories
    ctx.out(f"Plasma Bigscreen Suite {__version__}: installing for {getpass.getuser()}, without root.")
    for component in chosen.components:
        pin = pins[component.repo]
        how = f"its own {pin.entry.asset}, checked against SHA256SUMS first" if pin.entry else "see below"
        ctx.out(f"  {component.repo} {pin.version}: {how}")
    for app in chosen.apps:
        ctx.out(f"  {app.plan(ctx)}")
    ctx.out(f"  the suite's command in {ctx.paths.suite}, and {TIMER}")
    if auto_update:
        ctx.out("Automatic updates: on (each component's own nightly update, and the suite's).")
    else:
        ctx.out("Automatic updates: off (--no-auto-update): no component's timer and not the suite's.")


def install_component(ctx: Context, component: Component, auto_update: bool) -> str:
    """Install one component; returns "installed", "kept", "failed", or that it waits for root
    steps or a release the suite can check."""
    pin = ctx.versions.repositories[component.repo]
    have = component.installed(ctx.paths)
    if have is not None and (have == "unknown" or not newer(pin.version, have)):
        ctx.out(
            f"{component.repo} {have} is already installed; left as it is (its own updater keeps it current)."
        )
        return "kept"
    if pin.entry is None:
        ctx.out(
            f"{component.repo}: not installed: the tested release {pin.version} has no installer the suite "
            "can check against SHA256SUMS. Its own install line: "
            f"https://github.com/{ctx.versions.organization}/{component.repo}#install"
        )
        return apps.UNAVAILABLE
    if component.key == "remote":
        steps = remote_root_steps(ctx.system, ctx.guide())
        if steps:
            ctx.out(
                f"{component.repo}: not installed yet: it needs these steps as root first, "
                "then run this again:"
            )
            for step in steps:
                ctx.out(f"    {step}")
            return apps.NEEDS_ROOT
    downloads = ctx.paths.suite / "download"
    downloads.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=downloads) as folder:
        asset = pin.entry.asset
        try:
            files = ctx.fetcher.verified(
                ctx.releases(component.repo), pin.tag, [asset], Path(folder), {asset: pin.entry.sha256}
            )
        except IntegrityError as error:
            ctx.out(f"{component.repo}: refused, nothing was run: {error}")
            return "failed"
        except FetchError as error:
            ctx.out(f"{component.repo}: {error}")
            return "failed"
        args, env = pin.command()
        if not auto_update:
            args.append("--no-auto-update")
        ctx.out(f"{component.repo} {pin.version}: running its {asset} {' '.join(args)}".rstrip())
        code = ctx.system.script(files[asset], args, env)
    if code != 0:
        ctx.out(f"{component.repo}: its installer failed (exit status {code})")
        return "failed"
    return "installed"


def install_units(ctx: Context, auto_update: bool) -> bool:
    """Write the suite's update timer and service; enable the timer unless updates are off."""
    ctx.paths.units.mkdir(parents=True, exist_ok=True)
    (ctx.paths.units / TIMER).write_text((ctx.data / TIMER).read_text(encoding="utf-8"), encoding="utf-8")
    service = (ctx.data / f"{SERVICE}.in").read_text(encoding="utf-8")
    (ctx.paths.units / SERVICE).write_text(
        service.replace("@PROGRAM@", str(ctx.paths.program)), encoding="utf-8"
    )
    reloaded = ctx.system.systemctl("daemon-reload") == 0
    if not reloaded:
        ctx.out("Could not reload the user units; retry systemctl --user daemon-reload and the install.")
    action = "enable" if auto_update else "disable"
    changed = ctx.system.systemctl(action, "--now", TIMER) == 0
    if not changed:
        ctx.out(f"{TIMER} could not be {action}d; see: systemctl --user status {TIMER}")
    return reloaded and changed


def libraries(ctx: Context, installed: list[Component]) -> None:
    """What `doctor` says about the libraries the installed screens need (KDE Bigscreen UI).
    Printed only: never a failure, never installed here, and nothing when no screen needs one."""
    found = Findings()
    with ctx.guarded():
        bigscreen_ui.diagnose(ctx, installed, found)
    advice.faults(ctx, found)
    advice.tell(ctx, found)


def next_steps(ctx: Context, installed: list[str]) -> None:
    organization = ctx.versions.organization
    integration = ctx.versions.repositories.get("ha-bigscreen-bridge")
    settings = [c.settings_app for c in COMPONENTS if c.repo in installed and c.key != "bridge"]
    ctx.out("")
    ctx.out("Next:")
    if settings:
        ctx.out(
            f"  1. On the television, open {', '.join(settings)} from the application list and check them."
        )
    ctx.out("  2. In Home Assistant: HACS > Custom repositories, add")
    ctx.out(f"     https://github.com/{organization}/ha-bigscreen-bridge (type Integration), install")
    pinned = f" {integration.version}" if integration else ""
    ctx.out(f"     Bigscreen Bridge{pinned} and restart Home Assistant. Then add it under")
    ctx.out("     Settings > Devices & services and type the pairing code that Bridge Status")
    ctx.out("     shows on the television.")
    if "plasma-assist" in installed:
        ctx.out("  3. Connect Assist to Home Assistant: plasma-assist setup")
    ctx.out("See what is installed: bigscreen-suite status    Look for problems: bigscreen-suite doctor")
    if str(ctx.paths.bin) not in ctx.system.environ.get("PATH", "").split(":"):
        ctx.out(f'{ctx.paths.bin} is not on PATH; add it: export PATH="{ctx.paths.bin}:$PATH"')


def _refused(ctx: Context, chosen: Selection, item: Component | apps.App, have: bool) -> str:
    """Why `item` is not installed on a system that cannot run it: a failure when it was asked for
    by name, else only left out; "" to go on (always, unless enforcement is on)."""
    name = item.key if isinstance(item, apps.App) else item.repo
    if not advice.refused(ctx, item.repo, name, have):
        return ""
    return "failed" if item.repo in chosen.named else advice.NOT_HERE


def install(
    ctx: Context,
    only: str | None,
    auto_update: bool,
    program: Path | None,
    apps_wanted: str | None = None,
    everything: bool = False,
) -> int:
    """Install the chosen components and applications (selection.choose) and the suite; exit
    status 0, or 1 when anything failed."""
    chosen = choose(only, apps_wanted, everything)
    plan(ctx, chosen, auto_update)
    with ctx.locked():
        have = selfupdate.installed(ctx)
        if program is not None and have is not None and newer(have, __version__):
            ctx.out(f"bigscreen-suite {have} is installed, newer than this {__version__}; left as it is.")
        elif program is not None and not selfupdate.place(ctx, program, __version__):
            return 1
        results = {}
        for component in chosen.components:
            have = component.installed(ctx.paths) is not None
            results[component.repo] = _refused(ctx, chosen, component, have) or install_component(
                ctx, component, auto_update
            )
        for app in chosen.apps:
            have = app.installed(ctx) is not None
            results[app.key] = _refused(ctx, chosen, app, have) or app.install(ctx, auto_update)
        units = install_units(ctx, auto_update)
        record = state.read(ctx.paths.state / "install.json")
        record.update(at=state.now(), auto_update=auto_update, suite=__version__)
        record["results"] = {**record.get("results", {}), **results}
        # The applications the suite installed: a plain `uninstall` removes these and no others.
        ours = {*record.get("apps", []), *(a.key for a in chosen.apps if results[a.key] == apps.INSTALLED)}
        record["apps"] = sorted(ours)
        state.write(ctx.paths.state / "install.json", record)
    ctx.out("")
    for repo, result in results.items():
        ctx.out(f"{repo}: {result}")
    libraries(ctx, [c for c in chosen.components if results[c.repo] in ("installed", "kept")])
    next_steps(ctx, [repo for repo, result in results.items() if result in ("installed", "kept")])
    return 0 if units and "failed" not in results.values() else 1
