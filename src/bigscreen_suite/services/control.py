"""How the commands reach a running supervisor: one JSON object per connection over a Unix socket
in the user's own runtime folder, and one back."""

from __future__ import annotations

import contextlib
import json
import socket
from pathlib import Path

SOCKET = "supervisor.sock"
LIMIT = 1 << 16
PATIENCE = 20  # seconds: stopping a service may take its ten


def listen(folder: Path) -> socket.socket:
    path = folder / SOCKET
    path.unlink(missing_ok=True)  # only the holder of the lock comes here
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(path))
    path.chmod(0o600)
    server.listen(8)
    server.setblocking(False)
    return server


def receive(connection: socket.socket) -> dict:
    """The object on a connection; {} for anything else."""
    data = b""
    with contextlib.suppress(OSError):
        while not data.endswith(b"\n") and len(data) < LIMIT and (more := connection.recv(4096)):
            data += more
    try:
        value = json.loads(data)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def ask(folder: Path, do: str, name: str = "") -> dict | None:
    """The supervisor's answer; None when none runs."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(PATIENCE)
            connection.connect(str(folder / SOCKET))
            connection.sendall(json.dumps({"do": do, "name": name}).encode() + b"\n")
            return receive(connection)
    except OSError:
        return None
