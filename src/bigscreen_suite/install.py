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

import contextlib
import getpass
import tempfile
from collections.abc import Collection, Iterator, Mapping
from pathlib import Path

from . import __version__, advice, apps, bigscreen_ui, programs, selfupdate, services, state
from .components import COMPONENTS, Component, remote_root_steps
from .context import Context
from .fetch import FetchError, IntegrityError
from .findings import Findings
from .paths import NAME, TIMER
from .probe import value
from .requirements import Verdict
from .selection import Selection, choose
from .versions import newer

NOTHING_OFF: Mapping[str, str] = {}


def switched_off(ctx: Context, components: list[Component], never_on: Collection[str] = ()) -> dict[str, str]:
    """The automatic updates an earlier installation has and somebody switched off, with what
    switches each on again: {repository: how}. They stay off (docs/contracts.md, section 20).
    `never_on`: selfupdate.never_on."""
    before, found = services.previous(ctx) or ctx.services, {}
    for component in components:
        timer = before.unit(component.timer)
        if not component.switched_off(ctx.paths, timer, component.repo in never_on):
            continue
        enable = ctx.services.command("enable", component.timer)
        if component.key == "bridge" and not component.automatic(ctx.paths, timer):
            config = component.config(ctx.paths) / "config.json"
            found[component.repo] = f'"update": {{"auto": true}} in {config}, then {enable}'
        else:
            found[component.repo] = enable
    timer = before.unit(TIMER)
    if timer.off and not (NAME in never_on and timer.file == "disabled"):
        found[NAME] = ctx.services.command("enable", TIMER)
    return found


def plan(ctx: Context, chosen: Selection, auto_update: bool, off: Mapping[str, str] = NOTHING_OFF) -> None:
    pins = ctx.versions.repositories
    ctx.out(f"Plasma Bigscreen Suite {__version__}: installing for {getpass.getuser()}, without root.")
    for component in chosen.components:
        pin = pins[component.repo]
        how = f"its own {pin.entry.asset}, checked against SHA256SUMS first" if pin.entry else "see below"
        ctx.out(f"  {component.repo} {pin.version}: {how}")
    for app in chosen.apps:
        ctx.out(f"  {app.plan(ctx)}")
    ctx.out(f"  the suite's command in {ctx.paths.suite}, and {TIMER}")
    if off:
        ctx.out(f"Automatic updates: on, but off where they were switched off before: {', '.join(off)}.")
        ctx.out("To switch them on again:")
        for how in off.values():
            ctx.out(f"    {how}")
    elif auto_update:
        ctx.out("Automatic updates: on (each component's own nightly update, and the suite's).")
    else:
        ctx.out("Automatic updates: off (--no-auto-update): no component's timer and not the suite's.")


@contextlib.contextmanager
def _setting_kept(ctx: Context, component: Component, keep: bool) -> Iterator[None]:
    """The bridge's installer makes --no-auto-update its setting `update.auto`. With `keep` only its
    timer was switched off, by hand: the setting stays what the owner had, or enabling the timer
    again would bring no update."""
    path = component.config(ctx.paths) / "config.json"
    try:
        yield
    finally:
        now = state.read(path) if keep else {}
        if now and state.part(now, "update", dict).get("auto") is False:
            state.write(path, {**now, "update": {**now["update"], "auto": True}})


def install_component(
    ctx: Context,
    component: Component,
    auto_update: bool,
    moving: bool = False,
    made: dict | None = None,
    again: bool = False,
    timer_only: bool = False,
) -> str:
    """Install one component; returns "installed", "kept", "failed", or that it waits for root
    steps or a release the suite can check. `moving`: its services were left behind with another
    service manager. `made` is told where its compiled programs came from. `again`: the last install
    could not start its services, so that is tried once more. `timer_only`: its updates are off by its
    timer, and its own setting still says on."""
    pin = ctx.versions.repositories[component.repo]
    have = component.installed(ctx.paths)
    if have is not None and moving and not (have == pin.version and ctx.services.needs_installer(component)):
        if ctx.services.needs_installer(component):
            line = component.one_line(ctx.versions.organization)
            ctx.out(
                f"{component.repo} {have}: its services have to be made again for {ctx.services.name}, "
                f"by its own installer: {line}"
            )
            return "failed"
        return "kept" if ctx.services.adopt(component, auto_update) else "failed"
    if have is not None and not moving and (have == "unknown" or not newer(pin.version, have)):
        ctx.out(
            f"{component.repo} {have} is already installed; left as it is (its own updater keeps it current)."
        )
        if again and not ctx.services.needs_installer(component):
            return "kept" if ctx.services.adopt(component, auto_update) else "failed"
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
            fit = programs.judge(ctx, component, pin, Path(folder))
        except IntegrityError as error:
            ctx.out(f"{component.repo}: refused, nothing was run: {error}")
            return "failed"
        except FetchError as error:
            ctx.out(f"{component.repo}: {error}")
            return "failed"
        if fit.source and made is not None:
            made[component.repo] = {"version": pin.version, "from": fit.source, "refused": fit.codes}
        if fit.source == programs.BUILD:
            ctx.out(f"{component.repo}: its released programs do not fit this system: {fit.why}")
            if not advice.can_build(ctx) and not component.overlay:
                ctx.out(f"{component.repo}: not installed: building it here needs these first:")
                for line in advice.build_tools(ctx, component.repo):
                    ctx.out(f"    {line}")
                return advice.NOT_HERE
            ctx.out(f"{component.repo}: it is built here from the release's source instead")
        args, env = pin.command()
        args += fit.args
        env = {**env, **fit.env, **ctx.services.environment()}
        if not auto_update:
            args.append("--no-auto-update")
        ctx.out(f"{component.repo} {pin.version}: running its {asset} {' '.join(args)}".rstrip())
        with _setting_kept(ctx, component, timer_only):
            code = ctx.system.script(files[asset], args, env)
    if code != 0:
        ctx.out(f"{component.repo}: its installer failed (exit status {code})")
        return "failed"
    return "installed" if ctx.services.adopt(component, auto_update) else "failed"


def move(ctx: Context, chosen: Selection) -> dict[str, bool] | None:
    """When an earlier installation used another service manager: stop what it runs, and choose
    every installed component, so that all of them get their services here. Returns the
    automatic-update setting of each timer it had; None when nothing moves."""
    before = services.previous(ctx)  # `services.settle` has seen to it that this is meant
    if before is None or before.name == ctx.services.name:
        return None
    ctx.out(f"The services move from {before.name} to {ctx.services.name}; settings stay as they are.")
    installed = [c for c in COMPONENTS if c.installed(ctx.paths) is not None]
    chosen.components = [c for c in COMPONENTS if c in chosen.components or c in installed]
    return before.leave()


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


def _coming(ctx: Context, component: Component, moving: bool) -> str:
    """The release that runs when `component` has been installed: never an older one. Moving only
    takes over the services of the one that is there."""
    have, pin = component.installed(ctx.paths), ctx.versions.repositories[component.repo]
    if have is None or (not moving and have != "unknown" and newer(pin.version, have)):
        return pin.version
    return have


def _on(ctx: Context, component: Component, result: str) -> bool:
    """Whether the timer of a component whose updates are wanted is on after its install ended with
    `result`; switched on here when its installer had no reason to run again."""
    if not ctx.services.unit(component.timer).off:
        return True
    return result == "kept" and ctx.services.set_auto_update(component, True) == 0


def _no_build(ctx: Context, app: apps.App, judged: Verdict) -> str:
    """Says so and is "failed" when the application's release has nothing for this processor; "" to go
    on. Not only advice: asking Flatpak for it can only fail."""
    if all(unmet.code != "app.no-bundle" for unmet in judged.unmet):
        return ""
    machine = value(ctx.facts(), "cpu.machine")
    ctx.out(f"{app.key}: not installed: there is no build of it for {machine}; nothing was downloaded")
    return "failed"


def _refused(
    ctx: Context, chosen: Selection, item: Component | apps.App, have: bool, version: str | None = None
) -> str:
    """Why `item` is not installed on a system that cannot run it: a failure when it was asked for
    by name, else only left out; "" to go on (always, unless enforcement is on)."""
    name = item.key if isinstance(item, apps.App) else item.repo
    if not advice.refused(ctx, item.repo, name, have, version):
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
    ctx.services = services.settle(ctx)
    never_on = selfupdate.never_on(ctx, services.previous(ctx) or ctx.services)
    off = switched_off(ctx, chosen.components, never_on) if auto_update else {}
    plan(ctx, chosen, auto_update, off)
    with ctx.locked():
        have = selfupdate.installed(ctx)
        if program is not None and have is not None and newer(have, __version__):
            ctx.out(f"bigscreen-suite {have} is installed, newer than this {__version__}; left as it is.")
        elif program is not None and not selfupdate.place(ctx, program, __version__):
            return 1
        settings = move(ctx, chosen)
        failed: set[str] = set()  # by the last install; systemd's units are their installers' work
        record = state.read(ctx.paths.state / "install.json")
        # Until its updates are on, each that is new here counts as one whose timer was not reached,
        # unless they are not wanted.
        new = {c.repo for c in chosen.components if c.installed(ctx.paths) is None}
        if ctx.services.unit(TIMER).missing:
            new.add(NAME)
        told = {NAME, *(c.repo for c in chosen.components)}
        waits = (never_on | new) - set(off) if auto_update else never_on - told
        begun = {**record, selfupdate.NEVER_ON: selfupdate.to_record(ctx, waits)}
        if ctx.services.name != services.Systemd.name:
            # Known from here on: the components' installers ask for it, and so does whoever
            # clears up after an install that was cut off.
            failed = {n for n, r in state.part(record, "results", dict).items() if r == "failed"}
            begun["service_backend"] = ctx.services.name
        state.write(ctx.paths.state / "install.json", begun)
        ctx.services.prepare()
        results, verdicts, made = {}, {}, {}
        late = set(never_on)

        def wanted(name: str, timer: str) -> bool:
            """Neither moving nor installing again is a reason to turn on what was turned off."""
            on = name in never_on or (settings or {}).get(timer, True)
            return auto_update and name not in off and on

        for component in chosen.components:
            have = component.installed(ctx.paths) is not None
            moving = have and settings is not None
            version = _coming(ctx, component, moving)
            verdicts[component.repo] = advice.judge(ctx, component.repo, have, version)
            automatic = wanted(component.repo, component.timer)
            # Off, though not by the setting it keeps itself and not by the option given now.
            timer_only = (
                have
                and auto_update
                and not automatic
                and component.key == "bridge"
                and component.automatic(ctx.paths, ctx.services.unit(component.timer))
            )
            again = have and component.repo in failed
            result = _refused(ctx, chosen, component, have, version) or install_component(
                ctx, component, automatic, moving, made, again, timer_only
            )
            if result == advice.NOT_HERE and (component.repo in chosen.named or not ctx.enforce):
                result = "failed"
            results[component.repo] = result
            late.discard(component.repo)
            doubtful = automatic and (component.repo in never_on or result == "failed")
            if doubtful and not _on(ctx, component, result):
                late.add(component.repo)
        for app in chosen.apps:
            have = app.installed(ctx) is not None
            judged = verdicts[app.repo] = advice.judge(ctx, app.repo, have)
            results[app.key] = (
                _refused(ctx, chosen, app, have)
                or ("" if have else _no_build(ctx, app, judged))
                or app.install(ctx, auto_update)
            )
        nightly = wanted(NAME, TIMER)
        units = ctx.services.install_suite(nightly)
        record = state.read(ctx.paths.state / "install.json")
        late.discard(NAME)
        if nightly and not units and ctx.services.unit(TIMER).off:
            late.add(NAME)
        record[selfupdate.NEVER_ON] = selfupdate.to_record(ctx, late)
        kept = advice.record(ctx, verdicts)
        record["verdicts"] = {**state.part(record, "verdicts", dict), **kept["verdicts"]}
        record["programs"] = {**state.part(record, "programs", dict), **made}
        record["probe"] = kept["probe"]
        record["service_backend"] = ctx.services.name
        if services.VARIABLE in ctx.system.environ:
            record["service_backend_asked"] = services.asked(ctx)
        record.update(at=state.now(), auto_update=nightly, suite=__version__)
        record["results"] = {**state.part(record, "results", dict), **results}
        # The applications the suite installed: a plain `uninstall` removes these and no others.
        now = {a.key for a in chosen.apps if results[a.key] == apps.INSTALLED}
        ours = {*(key for key in state.part(record, "apps", list) if isinstance(key, str)), *now}
        record["apps"] = sorted(ours)
        state.write(ctx.paths.state / "install.json", record)
    ctx.out("")
    for repo, result in results.items():
        ctx.out(f"{repo}: {result}")
    libraries(ctx, [c for c in chosen.components if results[c.repo] in ("installed", "kept")])
    if starts := ctx.services.starts():
        ctx.out(starts)
    next_steps(ctx, [repo for repo, result in results.items() if result in ("installed", "kept")])
    return 0 if units and "failed" not in results.values() else 1
