"""Plan bounded mixed-release cross tests; no installed-system changes, no network without --resolve.

BIGSCREEN_CROSS_REFS has the same strictly parsed name=ref format as the cross build helper.
Print a GitHub matrix containing the tested set, proposed set, each single-component advance,
and each component left behind. Identical sets run only once (at most twelve jobs for five peers).

With `--resolve`, print the job outputs of cross.yml's plan instead ("name=value" lines): every
distinct ref is looked up once (`git ls-remote`), so all sets of a run test the same commits.
`matrix` then has the `commits` of each set and a `set-key` made of them. `first` (tested),
`second` (proposed) and `rest` are the same sets in the order in which builds can be shared:
the first two hold every commit of the plan, which `plan-commits` lists. `share` marks the sets
that hand on what they built, and `cache` those whose builds later runs may use: releases only.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import time
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.cross.support.builds import (  # noqa: E402
    COMMIT,
    ORGANIZATION,
    BuildFailed,
    _run,
    refs,
)


def matrix(environ: dict[str, str] | None = None) -> dict:
    baseline = refs({"BIGSCREEN_CROSS_REFS": ""})
    proposed = refs(environ)
    changed = [name for name in baseline if baseline[name] != proposed[name]]
    cases = []
    seen = set()

    def add(name: str, chosen: dict[str, str]) -> None:
        key = tuple(sorted(chosen.items()))
        if key not in seen:
            seen.add(key)
            cases.append({"id": name, "refs": " ".join(f"{repo}={ref}" for repo, ref in key)})

    add("tested", baseline)
    if changed:
        add("proposed", proposed)
        for name in changed:
            add(f"advance-{name}", {**baseline, name: proposed[name]})
            add(f"lagging-{name}", {**proposed, name: baseline[name]})
    return {"include": cases}


def commit_of(name: str, ref: str, run: Callable[[list[str]], str] = _run) -> str:
    """The commit `git fetch origin <ref>` would give; the plan fails when there is none."""
    if COMMIT.fullmatch(ref):
        return ref
    argv = ["git", "ls-remote", f"{ORGANIZATION}/{name}.git", ref, f"{ref}^{{}}"]
    for wait in (5, 10, 20, None):
        try:
            listed = run(argv)
            break
        except BuildFailed:
            if wait is None:
                raise
            time.sleep(wait)
    found = {full: commit for commit, full in (line.split("\t") for line in listed.splitlines())}
    for prefix in ("", "refs/", "refs/tags/", "refs/heads/"):  # git's own order
        for full in (f"{prefix}{ref}^{{}}", f"{prefix}{ref}"):  # an annotated tag's commit first
            if full in found:
                return found[full]
    raise SystemExit(f"{name} has no tag or branch {ref}")


def resolved(environ: dict[str, str] | None = None, resolve: Callable[[str, str], str] = commit_of) -> dict:
    cases = matrix(environ)["include"]
    known: dict[str, str] = {}
    for case in cases:
        words = case["refs"].split()
        for word in words:
            if word not in known:
                known[word] = resolve(*word.split("=", 1))
        case["commits"] = " ".join(f"{word.split('=', 1)[0]}={known[word]}" for word in words)
        case["share"] = case["id"] in ("tested", "proposed")
        released = all(re.fullmatch(r"[^=]+=v\d+\.\d+\.\d+", word) for word in words)
        case["cache"] = case["share"] and released
        case["set-key"] = hashlib.sha256(case["commits"].encode()).hexdigest()[:16]
    phases: dict[str, list] = {"first": [], "second": [], "rest": []}
    for case in cases:
        phases[{"tested": "first", "proposed": "second"}.get(case["id"], "rest")].append(case)
    pairs = dict.fromkeys(pair for case in cases for pair in case["commits"].split())
    return {
        "matrix": {"include": cases},
        **{name: {"include": chosen} for name, chosen in phases.items()},
        "plan-commits": " ".join(pairs),
    }


def outputs(plan: dict) -> str:
    return "\n".join(
        f"{name}={value if isinstance(value, str) else json.dumps(value, separators=(',', ':'))}"
        for name, value in plan.items()
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["--resolve"]:
        plan = resolved()
        print(outputs(plan))
        sets, revisions = len(plan["matrix"]["include"]), len(plan["plan-commits"].split())
        print(f"{sets} sets, {revisions} distinct revisions", file=sys.stderr)
    else:
        print(json.dumps(matrix(), separators=(",", ":")))
