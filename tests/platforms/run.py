"""Prepare a system of matrix.json for its tests, or run them (.github/workflows/platform-legs.yml):

    run.py setup TARGET    as root, inside the target's container
    run.py test TARGET     leaves $CI_RESULTS_DIR/integration.xml

Beside what the shared planner and rotation read, a target in a container has `packages` (what the
system needs on top of setup.sh's own; python3.14 is what doctor says to install beside a newer
one), `tests` (pytest's arguments), `family` and `expect` (see test_this_system.py), and where needed
`env` and `"os-release": false`. A `service-manager` is a container of its own (services.sh, by the
target's id). `cross` is cross.yml and never comes here.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def target(name: str) -> dict:
    for entry in json.loads((HERE / "matrix.json").read_text())["targets"]:
        if entry["id"] == name and entry["method"] in ("container", "python", "service-manager"):
            return entry
    raise SystemExit(f"run.py: matrix.json has no target {name} that can run here")


def setup(entry: dict) -> list[str]:
    if entry["method"] == "service-manager":
        return ["true"]
    flags = [] if entry.get("os-release", True) else ["--without-os-release"]
    return ["sh", str(HERE / "setup.sh"), *flags, *entry["packages"]]


def test(entry: dict, results: str) -> list[str]:
    if entry["method"] == "service-manager":
        return ["sh", str(HERE / "services.sh"), entry["id"], results]
    pytest = ["python", "-m", "pytest", "-p", "no:cacheprovider", *entry["tests"]]
    return ["sh", str(HERE / "as-tv.sh"), *pytest, f"--junitxml={results}/integration.xml"]


def environment(entry: dict) -> dict[str, str]:
    """What the tests in a container are told. The service manager's script tells them itself."""
    if entry["method"] != "container":
        return {}
    return {
        "PLATFORM_EXPECT": json.dumps(entry["expect"]),
        "PLATFORM_FAMILY": entry["family"],
        "PROBE_REPORT": "probe-report/probe.json",
        "SERVICES_BACKEND": "xdg-supervisor",
        **entry.get("env", {}),
    }


def main(argv: list[str]) -> None:
    if len(argv) != 2 or argv[0] not in ("setup", "test"):
        raise SystemExit("run.py: setup TARGET or test TARGET")
    entry = target(argv[1])
    command = setup(entry) if argv[0] == "setup" else test(entry, os.environ["CI_RESULTS_DIR"])
    os.execvpe(command[0], command, {**os.environ, **environment(entry)})


if __name__ == "__main__":
    main(sys.argv[1:])
