"""Fail when CI depends on KDE neon's servers (run by lint).

    python packaging/neon_free.py [FOLDER]

When the neon archive is down, nothing that needs it can pass. So only the scheduled neon-live
workflow, which no pull request, release or version proposal waits for, may use it. This checks
every tracked file but documents and pictures, not only the files a workflow names today, for:

- a neon host or image, anywhere but in LIVE;
- a mention of a file of LIVE, which would run it from somewhere else;
- a setup script run from a component's checkout: those of released tags add the neon archive;
- a trigger of the neon-live workflow that a pull request, a push or another workflow can pull.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ".github/workflows/neon-live.yml"
SETUP = "tests/cross/support/setup-neon.sh"
KEYRING = "tests/cross/support/neon-archive-keyring.asc"
LIVE = {WORKFLOW, SETUP, KEYRING}
SELF = {"packaging/neon_free.py", "tests/unit/test_neon_free.py"}
DOCUMENTS = {".md", ".png", ".jpg", ".svg"}

HOST = re.compile(r"neon\.kde\.org|files\.kde\.org/neon|kdeneon/|invent-registry\.kde\.org/neon", re.I)
LIVE_FILE = re.compile("|".join(re.escape(Path(name).name) for name in sorted(LIVE)))
COMPONENT_SCRIPT = re.compile(r"\.cross/src/|\bci/setup\.sh\b")
# Also `on: push` and `on: [push]` in one line.
TRIGGER = re.compile(
    r"^(?:\s*|on:.*\W)[\"']?(?:pull_request|pull_request_target|push|workflow_call|workflow_run)\b"
)


def check(name: str, text: str) -> list[str]:
    """What is wrong with one file, as "name:line: problem"."""
    if name in SELF or Path(name).suffix in DOCUMENTS:
        return []
    if name in LIVE:
        rules = [(TRIGGER, "the live neon workflow must not run for")] if name == WORKFLOW else []
    else:
        rules = [
            (HOST, "depends on a KDE neon server:"),
            (LIVE_FILE, "uses a file of the live neon workflow:"),
            (COMPONENT_SCRIPT, "runs a component's own setup script:"),
        ]
    return [
        f"{name}:{number}: {problem} {match[0].strip()}"
        for number, line in enumerate(text.splitlines(), 1)
        for rule, problem in rules
        for match in rule.finditer(line)
    ]


def tracked(folder: Path) -> list[str]:
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=folder, capture_output=True, text=True, check=True)
    return [name for name in listed.stdout.split("\0") if name]


def problems(folder: Path, names: list[str]) -> list[str]:
    found = []
    for name in names:
        path = folder / name
        if path.is_file():
            found += check(name, path.read_text(encoding="utf-8", errors="replace"))
    return found


def main(argv: list[str]) -> int:
    folder = Path(argv[0]) if argv else ROOT
    names = tracked(folder)
    if not any(name.startswith(".github/workflows/") for name in names):
        print(f"{folder}: no tracked workflow to check", file=sys.stderr)
        return 1
    found = problems(folder, names)
    print("\n".join(found) or f"{len(names)} files: nothing required depends on KDE neon's servers")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
