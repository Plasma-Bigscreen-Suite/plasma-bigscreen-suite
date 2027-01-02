"""What the supervisor started, on disk, so that the next one can end what a supervisor that was
killed left behind: the programs run in sessions of their own and outlive it.

A process is known by its number together with when it began and in which boot, because numbers are
used again. The file is among the suite's records and not in the runtime folder, which may be gone
after a logout that killed the supervisor and not its programs.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import time
from collections.abc import Mapping
from pathlib import Path

from .. import state

FILE = "running.json"


def identity(pid: int, proc: Path = Path("/proc")) -> str:
    """The same for one process as long as it runs, and for no other; "" when none has the number."""
    if (proc / "self").exists():
        try:
            # After the name, which may hold anything: the state, and as the 20th when it began.
            words = (proc / str(pid) / "stat").read_text(errors="replace").rpartition(")")[2].split()
            boot = (proc / "sys/kernel/random/boot_id").read_text().strip()
        except OSError:
            return ""
        return "" if words[0] in "ZX" else f"{boot} {words[19]}"
    # A system without /proc, such as a BSD.
    try:
        done = subprocess.run(
            ["ps", "-o", "stat=,lstart=", "-p", str(pid)], capture_output=True, text=True, check=False
        )
    except OSError:
        return ""
    status, _, began = done.stdout.strip().partition(" ")
    return "" if status.startswith("Z") else began.strip()


def space(proc: Path = Path("/proc")) -> str:
    """Where process numbers mean the same: this boot, and in it a container's own numbers. "" where
    that cannot be told."""
    try:
        boot = (proc / "sys/kernel/random/boot_id").read_text().strip()
        return f"{boot} {(proc / 'self/ns/pid').readlink()}"
    except OSError:
        return ""


def _entry(pid: int) -> dict:
    return {"pid": pid, "id": identity(pid)}


def record(folder: Path, programs: Mapping[str, int], runtime: Path) -> None:
    """Note this supervisor, the runtime folder it is asked through, and what it runs, by name."""
    found = {name: _entry(pid) for name, pid in programs.items() if pid > 0}
    me = {**_entry(os.getpid()), "space": space(), "folder": str(runtime)}
    state.write(folder / FILE, {"supervisor": me, "programs": found})


def _still(entry) -> bool:
    """Whether what was noted is running, and is what was noted."""
    if not isinstance(entry, dict) or not entry.get("id"):
        return False
    pid = entry.get("pid")
    return isinstance(pid, int) and pid > 1 and identity(pid) == entry["id"]


def where(folder: Path) -> Path | None:
    """The runtime folder of the supervisor that runs now, whatever this shell's is."""
    noted = state.part(state.read(folder / FILE), "supervisor", dict)
    named = state.part(noted, "folder", str)
    return Path(named) if named and _still(noted) else None


def away(folder: Path) -> bool:
    """Whether the supervisor that was noted may run where this shell cannot see it: in this boot,
    outside or inside a container."""
    noted = state.part(state.read(folder / FILE), "supervisor", dict)
    boot, _, numbers = state.part(noted, "space", str).partition(" ")
    here, _, ours = space().partition(" ")
    return boot == here and numbers != ours


def _signal(entry: dict, number: int) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(entry["pid"], number)  # each leads a group of its own


def end_left(folder: Path, patience: float) -> list[str]:
    """End what an earlier supervisor left running, with everything it started; the names. Only for
    who holds the supervisor's lock."""
    noted = state.read(folder / FILE)
    supervisor, programs = noted.get("supervisor"), noted.get("programs")
    if not isinstance(programs, dict):
        return []
    if _still(supervisor) and supervisor["pid"] != os.getpid():
        return []  # it lives, with another runtime folder: they are not left behind
    left = {name: entry for name, entry in programs.items() if _still(entry)}
    for entry in left.values():
        _signal(entry, signal.SIGTERM)
    until, waiting = time.monotonic() + patience, dict(left)
    while waiting := {name: entry for name, entry in waiting.items() if _still(entry)}:
        if time.monotonic() >= until:
            for entry in waiting.values():
                _signal(entry, signal.SIGKILL)
            break
        time.sleep(0.05)
    (folder / FILE).unlink(missing_ok=True)
    return list(left)
