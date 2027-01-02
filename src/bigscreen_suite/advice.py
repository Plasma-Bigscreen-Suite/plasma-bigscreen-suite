"""What this system can and cannot do for each component, in words (docs/contracts.md, section 16).

Every component is judged on its own, from the probe's facts and its own declaration: one that
cannot run here changes nothing for the others. Until BIGSCREEN_SUITE_ENFORCE=1 is the default
this is advice: it is printed, and everything goes on as it did before. An error in here is a
fault of the suite and no news about the system: it is reported and refuses nothing.
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Mapping
from pathlib import Path

from . import bigscreen_ui, instructions, requirements
from .components import COMPONENTS
from .context import Context
from .findings import LIMITATION, PROBLEM, WARNING, Findings, block
from .instructions import remedy
from .probe import PROBE_VERSION, incompatibilities, value
from .requirements import OK, UNSURE, USABLE, Unmet, Verdict
from .services import Stored
from .versions import newer

NOT_HERE = "not supported here"
# Said by doctor's own checks of Bigscreen Remote, in the words it has always used.
SAID = frozenset({"input.uinput-denied", "cec.no-client"})
# What a remedy must carry to be put into words.
REMEDY_NEEDS = {"package": ("capabilities",), "build": ("capabilities",), "text": ("text",)}
LOOSE = frozenset({"binary.system-unknown"})  # nothing to compare with is not a finding
SHIPPED = "requirements.json"  # what a component's installer may leave in its data folder


def _worded(item: Mapping) -> None:
    """RequirementsError unless a requirement's remedy has what putting it into words takes."""
    for key in REMEDY_NEEDS.get(item["remedy"]["kind"], ()):
        if not item["remedy"].get(key):
            raise requirements.RequirementsError(f"{item['id']}: remedy.{key} is missing")


def _brought(ctx: Context, repo: str) -> Mapping | None:
    """What the installed release says it needs itself. None when it says nothing, or is older than
    the tested release: that one is what an update brings, and the suite's own data is about it."""
    component = next((c for c in COMPONENTS if c.repo == repo), None)
    have = component.installed(ctx.paths) if component else None
    if have in (None, "unknown") or newer(ctx.versions.repositories[repo].version, have):
        return None
    path = component.data(ctx.paths) / SHIPPED
    if not path.exists():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise requirements.RequirementsError("not a declaration")
        if requirements.check(raw)["component"] != repo:
            raise requirements.RequirementsError(f"it is about {raw['component']}")
        for item in requirements.every({repo: raw}):
            _worded(item)
    except (OSError, ValueError) as error:
        raise requirements.RequirementsError(f"{path}: {error}") from None
    return raw


def declaration_of(ctx: Context, repo: str, installed: bool) -> Mapping | None:
    """What `repo` needs: as its installed release says, else as the suite's own data has it."""
    ours = ctx.declarations().get(repo)
    if installed:
        with ctx.guarded():
            return _brought(ctx, repo) or ours
    return ours


def _release(ctx: Context, repo: str, installed: bool) -> str | None:
    """The release a verdict is about: the installed one, else the tested one."""
    if installed:
        return next((c.installed(ctx.paths) for c in COMPONENTS if c.repo == repo), None)
    pin = ctx.versions.repositories.get(repo)
    return pin.version if pin else None


def verdict(ctx: Context, repo: str, installed: bool = False, version: str | None = None) -> Verdict:
    """What this system can do for one component or application; "ok" when it declares nothing.
    `version`: the release it is about, when that is not the one that is there now."""
    declaration = declaration_of(ctx, repo, installed)
    if declaration is None:
        return Verdict(repo, OK)
    if installed and _described(ctx, repo):
        # What is declared is what its tested release needs; the installed one brought more.
        needs = declaration.get("requires", [])
        kept = [item for item in needs if item["code"] != "service.no-user-manager"]
        declaration = {**declaration, "requires": kept}
    version = version or _release(ctx, repo, installed)
    judged = requirements.evaluate(declaration, ctx.facts(), installed, version)
    return dataclasses.replace(judged, plan=plan(ctx, declaration))


def _described(ctx: Context, repo: str) -> bool:
    """Whether the installed release says how to run it without systemd, and something here does."""
    ours = [component for component in COMPONENTS if component.repo == repo]
    return isinstance(ctx.services, Stored) and any(not ctx.services.needs_installer(c) for c in ours)


# What a release has one compiled program for, unless its artifacts.json says more.
PREBUILT = {"cpu.machine": "x86_64", "cpu.bits": 64, "libc.kind": "glibc"}


def plan(ctx: Context, declaration) -> dict[str, str]:
    """How it would be installed here, before a release is looked at: its files decide in the end
    (programs.py)."""
    binary = "none"
    if (declaration.get("runtime") or {}).get("binary"):
        if all(value(ctx.facts(), name) == wanted for name, wanted in PREBUILT.items()):
            binary = "prebuilt"
        elif can_build(ctx):
            binary = "build"
    return {"binary": binary, "service": ctx.services.name, "updates": ctx.services.updates}


def can_build(ctx: Context) -> bool:
    return all(value(ctx.facts(), f"build.{tool}") is not False for tool in ("cmake", "cxx"))


def build_tools(ctx: Context, repo: str) -> list[str]:
    """How to get what building `repo` here needs, from its own declaration."""
    lines: list[str] = []
    with ctx.guarded():
        for item in requirements.every({repo: ctx.declarations()[repo]}):
            if item["remedy"]["kind"] == "build":
                lines += remedy(ctx.guide(), item["remedy"], repo)
    return lines


def record(ctx: Context, judged: dict[str, Verdict]) -> dict:
    """What install.json keeps of the verdicts, and of the facts they were made from."""
    facts: dict = {}
    with ctx.guarded():
        names = {name for v in judged.values() for name in v.facts}
        facts = {name: value(ctx.facts(), name) for name in sorted(names)}
    return {
        "verdicts": {
            repo: {"state": v.state, "unmet": [unmet.id for unmet in v.unmet], "plan": dict(v.plan)}
            for repo, v in judged.items()
        },
        "probe": {"version": PROBE_VERSION, "facts": facts},
    }


def check(data) -> None:
    """Raise when what is said about systems cannot be read, or asks for a package nobody named.
    Part of the health check, so that a release with such data is not switched to."""
    wanted = {
        *bigscreen_ui.BUILD,
        *bigscreen_ui.FRAMEWORKS.values(),
        bigscreen_ui.KIRIGAMI_PACKAGE,
        bigscreen_ui.NAME,
        "cec-client",
    }
    declarations = requirements.load((data / "requirements.json").read_text(encoding="utf-8"))
    for item in requirements.every(declarations):
        wanted.update(item["remedy"].get("capabilities", []))
        _worded(item)
    known = instructions.load((data / "capabilities.toml").read_text(encoding="utf-8"))
    instructions.check(known, sorted(wanted))


def faults(ctx: Context, found: Findings) -> None:
    """Add what Context.guarded kept, each once per command."""
    for text in ctx.faults[ctx.faults_told :]:
        found.add(
            WARNING,
            "bigscreen-suite",
            f"it could not work out everything this system can do ({text}). Nothing is refused for that; ",
            "this is a fault in the suite: please report it",
            code="suite.advice-failed",
            found=text,
        )
    ctx.faults_told = len(ctx.faults)


def judge(ctx: Context, repo: str, installed: bool, version: str | None = None) -> Verdict:
    """`verdict`, or that it cannot be told when working it out fails."""
    judged = Verdict(repo, UNSURE)
    with ctx.guarded():
        judged = verdict(ctx, repo, installed, version)
    return judged


def _add(
    ctx: Context, found: Findings, level: str, subject: str, unmet: Unmet, text: str, feature=""
) -> None:
    lines = remedy(ctx.guide(), unmet.remedy, subject)
    found.add(
        level,
        subject,
        text,
        block(lines),
        code=unmet.code,
        feature=feature,
        found=unmet.found,
        wanted=unmet.wanted,
        kind=unmet.remedy["kind"],
        fix=lines,
    )


def explain(ctx: Context, subject: str, judged: Verdict, found: Findings) -> None:
    """Add a verdict's reasons to `found`, each with its way out."""
    for unmet in judged.unmet:
        if ctx.enforce:
            level, says = PROBLEM, "it cannot run here"
        else:
            level, says = WARNING, "it may not run here"
        if unmet.undecided:
            says = "whether it can run here is not known"
        _add(ctx, found, level, subject, unmet, f"{says}: {unmet.why}.")
    for lost in judged.limited:
        for unmet in lost.unmet:
            if unmet.code in SAID:
                continue
            text = f"{lost.title}: not available here: {unmet.why}. {lost.without}"
            _add(ctx, found, LIMITATION, subject, unmet, text, lost.feature)


def programs(ctx: Context, subject: str, folder: Path, found: Findings) -> None:
    """Add why the installed programs in `folder` cannot run here, from their files alone."""
    host = ctx.host()
    for name in host.list(str(folder)):
        for code, why in incompatibilities(host, f"{folder}/{name}"):
            if code not in LOOSE:
                text = f"{name} cannot run here: {why}; run its installer again, which then builds it here"
                found.add(PROBLEM if ctx.enforce else WARNING, subject, text, code=code, found=why)


def tell(ctx: Context, found: Findings) -> None:
    for level, subject, message in found:
        ctx.out(f"{level}: {subject}: {message}")


def refused(ctx: Context, repo: str, name: str, installed: bool, version: str | None = None) -> bool:
    """Say what `repo` (called `name`) cannot do here; True when enforcement is on and it must not
    be touched."""
    judged = Verdict(repo, OK)
    found = Findings()
    with ctx.guarded():
        judged = verdict(ctx, repo, installed, version)
        explain(ctx, name, judged, found)
    faults(ctx, found)
    tell(ctx, found)
    if judged.usable or not ctx.enforce:
        return False
    ctx.out(f"{name}: {USABLE[judged.state]}; nothing was downloaded or changed")
    return True
