"""`bigscreen-suite run NAME`: what runit and dinit start for a service. It waits for what the
service starts after, sends its output to the service's log, and becomes the service."""

from __future__ import annotations

import contextlib
import os
import time

from . import logs, session
from .native import MARK
from .store import Store
from .supervisor import PIPEWIRE


def run(ctx, name: str, execute=os.execvpe, sleep=time.sleep) -> int:
    spec = Store(ctx.paths).specs().get(name)
    if spec is None or spec.schedule:
        ctx.out(f"{name} is not a service of this installation")
        return 1
    log = logs.attach(ctx.paths.state, name)
    told = ctx.services.environment()
    environ = {**ctx.system.environ, **told}
    folder = session.private(session.runtime(environ, ctx.paths.state))
    waiting = folder / f"{MARK}{name}"
    waiting.touch()  # here already, but after a login
    if spec.session:
        while not (handed := session.handed_over(folder)):
            sleep(1)
        environ.update({**handed, **told})
    if "pipewire" in spec.after:
        for _ in range(PIPEWIRE):
            if session.pipewire(environ):
                break
            sleep(1)
    waiting.unlink(missing_ok=True)
    try:
        execute(spec.program[0], list(spec.program), {**environ, **spec.environment})
    except OSError as error:
        with contextlib.suppress(OSError):
            os.write(log, f"cannot start {spec.program[0]}: {error}\n".encode())
    return 127
