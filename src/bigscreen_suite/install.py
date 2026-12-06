"""`bigscreen-suite install`: each component through its own released installer, then the suite.

For every chosen component the release named in the tested set is used: its installer asset is
downloaded, checked against the hash recorded in versions.toml and against the release's
SHA256SUMS, and only then run, with no terminal input. A component that is already at that release
or newer is left alone: its own updater keeps it current. One failure does not stop the others.
"""

from __future__ import annotations

import getpass
import tempfile
from pathlib import Path

from . import __version__, selfupdate, state
from .components import COMPONENTS, Component, select
from .context import Context
from .fetch import FetchError, IntegrityError
from .paths import SERVICE, TIMER
from .versions import newer


def plan(ctx: Context, chosen: list[Component], auto_update: bool) -> None:
    pins = ctx.versions.repositories
    ctx.out(f"Plasma Bigscreen Suite {__version__}: installing for {getpass.getuser()}, without root.")
    for component in chosen:
        pin = pins[component.repo]
        ctx.out(
            f"  {component.repo} {pin.version}: its own {pin.entry.asset}, checked against SHA256SUMS first"
        )
    ctx.out(f"  the suite's command in {ctx.paths.suite}, and {TIMER}")
    if auto_update:
        ctx.out("Automatic updates: on (each component's own nightly update, and the suite's).")
    else:
        ctx.out("Automatic updates: off (--no-auto-update): no component's timer and not the suite's.")


def install_component(ctx: Context, component: Component, auto_update: bool) -> str:
    """Install one component; returns "installed", "kept" or "failed"."""
    pin = ctx.versions.repositories[component.repo]
    have = component.installed(ctx.paths)
    if have is not None and (have == "unknown" or not newer(pin.version, have)):
        ctx.out(
            f"{component.repo} {have} is already installed; left as it is (its own updater keeps it current)."
        )
        return "kept"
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
    ctx.system.systemctl("daemon-reload")
    if auto_update:
        return ctx.system.systemctl("enable", "--now", TIMER) == 0
    ctx.system.systemctl("disable", "--now", TIMER)
    return True


def next_steps(ctx: Context, installed: list[str]) -> None:
    organization = ctx.versions.organization
    integration = ctx.versions.repositories.get("ha-bigscreen-bridge")
    apps = [c.settings_app for c in COMPONENTS if c.repo in installed and c.key != "bridge"]
    ctx.out("")
    ctx.out("Next:")
    if apps:
        ctx.out(f"  1. On the television, open {', '.join(apps)} from the application list and check them.")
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


def install(ctx: Context, only: str | None, auto_update: bool, program: Path | None) -> int:
    """Install the chosen components and the suite; exit status 0, or 1 when anything failed."""
    chosen = select(only)
    plan(ctx, chosen, auto_update)
    with state.locked(ctx.paths.state):
        have = selfupdate.installed(ctx)
        if program is not None and have is not None and newer(have, __version__):
            ctx.out(f"bigscreen-suite {have} is installed, newer than this {__version__}; left as it is.")
        elif program is not None and not selfupdate.place(ctx, program, __version__):
            return 1
        results = {c.repo: install_component(ctx, c, auto_update) for c in chosen}
        units = install_units(ctx, auto_update)
        record = state.read(ctx.paths.state / "install.json")
        record.update(at=state.now(), auto_update=auto_update, suite=__version__)
        record["results"] = {**record.get("results", {}), **results}
        state.write(ctx.paths.state / "install.json", record)
    ctx.out("")
    for repo, result in results.items():
        ctx.out(f"{repo}: {result}")
    if not units:
        ctx.out(f"{TIMER} could not be enabled; see: systemctl --user status {TIMER}")
    next_steps(ctx, [repo for repo, result in results.items() if result != "failed"])
    return 0 if units and "failed" not in results.values() else 1
