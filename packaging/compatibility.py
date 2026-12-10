"""Plan bounded mixed-release cross tests; no network access or installed-system changes.

BIGSCREEN_CROSS_REFS has the same strictly parsed name=ref format as the cross build helper.
Print a GitHub matrix containing the tested set, proposed set, each single-component advance,
and each component left behind. Identical sets run only once (at most twelve jobs for five peers).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests.cross.support.builds import refs  # noqa: E402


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


if __name__ == "__main__":
    print(json.dumps(matrix(), separators=(",", ":")))
