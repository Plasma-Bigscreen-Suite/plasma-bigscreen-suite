"""What this system can and cannot do for each component, in words (docs/contracts.md, section 16).

Every component is judged on its own, from the probe's facts and its own declaration: one that
cannot run here changes nothing for the others. Until BIGSCREEN_SUITE_ENFORCE=1 is the default
this is advice: it is printed, and everything goes on as it did before. An error in here is a
fault of the suite and no news about the system: it is reported and refuses nothing.
"""

from __future__ import annotations

from pathlib import Path

from . import bigscreen_ui, instructions, requirements
from .context import Context
from .findings import LIMITATION, PROBLEM, WARNING, Findings, block
from .instructions import remedy
from .probe import incompatibilities
from .requirements import OK, UNSURE, USABLE, Unmet, Verdict

NOT_HERE = "not supported here"
# Said by doctor's own checks of Bigscreen Remote, in the words it has always used.
SAID = frozenset({"input.uinput-denied", "cec.no-client"})
# What a remedy must carry to be put into words.
REMEDY_NEEDS = {"package": ("capabilities",), "build": ("capabilities",), "text": ("text",)}
LOOSE = frozenset({"binary.system-unknown"})  # nothing to compare with is not a finding


def verdict(ctx: Context, repo: str, installed: bool = False) -> Verdict:
    """What this system can do for one component or application; "ok" when it declares nothing."""
    declaration = ctx.declarations().get(repo)
    if declaration is None:
        return Verdict(repo, OK)
    return requirements.evaluate(declaration, ctx.facts(), installed)


def check(data) -> None:
    """Raise when what is said about systems cannot be read, or asks for a package nobody named.
    Part of the health check, so that a release with such data is not switched to."""
    wanted = {
        *bigscreen_ui.BUILD,
        *bigscreen_ui.FRAMEWORKS.values(),
        bigscreen_ui.KIRIGAMI_PACKAGE,
        "cec-client",
    }
    declarations = requirements.load((data / "requirements.json").read_text(encoding="utf-8"))
    for item in requirements.every(declarations):
        wanted.update(item["remedy"].get("capabilities", []))
        for key in REMEDY_NEEDS.get(item["remedy"]["kind"], ()):
            if not item["remedy"].get(key):
                raise requirements.RequirementsError(f"{item['id']}: remedy.{key} is missing")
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


def judge(ctx: Context, repo: str, installed: bool) -> Verdict:
    """`verdict`, or that it cannot be told when working it out fails."""
    judged = Verdict(repo, UNSURE)
    with ctx.guarded():
        judged = verdict(ctx, repo, installed)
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


def refused(ctx: Context, repo: str, name: str, installed: bool) -> bool:
    """Say what `repo` (called `name`) cannot do here; True when enforcement is on and it must not
    be touched."""
    judged = Verdict(repo, OK)
    found = Findings()
    with ctx.guarded():
        judged = verdict(ctx, repo, installed)
        explain(ctx, name, judged, found)
    faults(ctx, found)
    tell(ctx, found)
    if judged.usable or not ctx.enforce:
        return False
    ctx.out(f"{name}: {USABLE[judged.state]}; nothing was downloaded or changed")
    return True
