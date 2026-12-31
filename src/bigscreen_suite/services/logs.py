"""One log file per service, for backends without a journal: <data>/bigscreen-suite/state/log/."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

LIMIT = 1 << 20


def path(state: Path, name: str) -> Path:
    return state / "log" / f"{name}.log"


def trim(log: Path, limit: int = LIMIT) -> None:
    """Keep what a log has as <name>.log.1 once it is larger than `limit`, and empty it. The
    service may hold it open: it appends, so it goes on at the new beginning. When there is no room
    to keep what it has, that is lost: a log must not be what fills the disk."""
    if log.exists() and log.stat().st_size > limit:
        kept = log.with_name(log.name + ".1")
        try:
            shutil.copyfile(log, kept)
        except OSError:
            kept.unlink(missing_ok=True)
        os.truncate(log, 0)


def attach(state: Path, name: str) -> int:
    """Send this process's own output there, so that nothing a service manager starts fails unseen. Without a
    log, on a full disk, it goes on with the output it has."""
    try:
        log = open_log(state, name)
    except OSError:
        return 2
    for stream in (1, 2):
        os.dup2(log, stream)
    return log


def open_log(state: Path, name: str) -> int:
    """A file descriptor that appends to the service's log, which others cannot read."""
    log = path(state, name)
    log.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    trim(log)
    return os.open(log, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
