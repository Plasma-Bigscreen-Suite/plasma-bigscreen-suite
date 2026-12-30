"""What this system can and cannot do for each component, in words (docs/contracts.md, section 16).

Every component is judged on its own, from the probe's facts and its own declaration: one that
cannot run here changes nothing for the others. Until BIGSCREEN_SUITE_ENFORCE=1 is the default
this is advice: it is printed, and everything goes on as it did before.
"""

from __future__ import annotations

from pathlib import Path

from . import requirements
from .context import Context
from .findings import LIMITATION, PROBLEM, WARNING, Findings, block
from .instructions import remedy
from .probe import incompatibilities
from .requirements import OK, USABLE, Unmet, Verdict

NOT_HERE = "not supported here"
# Said by doctor's own checks of Bigscreen Remote, in the words it has always used.
SAID = frozenset({"input.uinput-denied", "cec.no-client"})
LOOSE = frozenset({"binary.system-unknown"})  # nothing to compare with is not a finding


def verdict(ctx: Context, repo: str, installed: bool = False) -> Verdict:
    """What this system can do for one component or application; "ok" when it declares nothing."""
    declaration = ctx.declarations().get(repo)
    if declaration is None:
        return Verdict(repo, OK)
    return requirements.evaluate(declaration, ctx.facts(), installed)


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
    judged = verdict(ctx, repo, installed)
    found = Findings()
    explain(ctx, name, judged, found)
    tell(ctx, found)
    if judged.usable or not ctx.enforce:
        return False
    ctx.out(f"{name}: {USABLE[judged.state]}; nothing was downloaded or changed")
    return True
