"""`bigscreen-suite supervise`: keeps the services running and runs the jobs at their times, on
systems without a service manager that does (docs/contracts.md, section 19).

Started by the desktop's autostart, so it lives as long as the session and has its environment.
With `--timers` it only runs the jobs, for runit and dinit, which keep the services themselves.

It is one loop without threads: `step` looks at the clock and the children and returns how long
nothing will be due; requests (control.py), a child that ended and signals wake it. Everything it
uses is imported at the start, because an update of the suite replaces the file it came from; the
new release takes over at the next login. The jobs always run the current one.
"""

from __future__ import annotations

import collections
import contextlib
import fcntl
import hashlib
import json
import math
import os
import select
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from .. import state
from . import control, logs, running, session
from .spec import Schedule, Spec
from .store import Store

ACTIVE, INACTIVE, FAILED = "active", "inactive", "failed"
STOPPING = 10  # seconds between asking a program to end and ending it
LEAVE = 3  # and until one that cannot be ended is left
PIPEWIRE = 30  # seconds a service waits for PipeWire before it is started without
LOOK = 5  # seconds: how soon the end of the session is noticed
TRIM = 60
AGAIN = 1  # seconds until the loop goes on after an error nobody expected
OWN_LOG = "bigscreen-suite-services"  # what the supervisor itself says
TAKE_OVER = 25  # seconds the supervisor of an earlier session gets to stop


def share(name: str, spread: int, machine: str) -> int:
    """This computer's part of a job's spread, in seconds: always the same one, so the televisions
    do not all ask at once and a restart does not move the time."""
    digest = hashlib.sha256(f"{machine}\0{name}".encode()).digest()
    return int.from_bytes(digest[:8], "big") % spread if spread else 0


def last_time(schedule: Schedule, offset: int, now: float) -> float:
    """The latest moment at or before `now` the job was to run, in local time."""
    hour, minute = (int(part) for part in schedule.at.split(":"))
    day = datetime.fromtimestamp(now).replace(hour=hour, minute=minute, second=0, microsecond=0)
    while (moment := day.timestamp() + offset) > now:
        day -= timedelta(days=1)
    return moment


@dataclass
class Task:
    """One service or job, and what became of it."""

    spec: Spec
    wanted: bool = False
    process: subprocess.Popen | None = None
    since: float = 0  # wall clock
    asked: float = 0  # monotonic: when it was wanted, for what it waits for
    at: float = 0  # monotonic: not started again before
    starts: collections.deque = field(default_factory=collections.deque)
    failed: bool = False
    last_exit: int | None = None
    kill_at: float | None = None

    @property
    def active(self) -> str:
        if self.process is not None:
            return ACTIVE
        return FAILED if self.failed else INACTIVE


class Supervisor:
    def __init__(
        self,
        store: Store,
        records: Path,
        folder: Path,
        environ: dict[str, str],
        machine: str,
        timers_only: bool = False,
        out=print,
        clock=time.time,
        monotonic=time.monotonic,
        spawn=subprocess.Popen,
    ) -> None:
        self.store, self.records, self.folder = store, records, folder
        self.environ, self.machine, self.timers_only = environ, machine, timers_only
        self.out, self.clock, self.monotonic, self.spawn = out, clock, monotonic, spawn
        self.tasks: dict[str, Task] = {}
        self.ending = False
        self.leaving: dict[str, Task] = {}  # removed services that have not ended yet
        self.bound = not timers_only and session.display(environ) is not None
        self.greeted: set[str] = set()  # jobs that ran since the session started
        self.session_at = monotonic() if not timers_only or session.handed_over(folder) else None
        self.trim_at = monotonic() + TRIM
        self.troubles: set[str] = set()
        self.stamps = {
            name: at
            for name, at in state.read(records / "jobs.json").items()
            if isinstance(at, int | float) and math.isfinite(at)
        }
        self.load()

    # What goes wrong around it: a full disk must not end the services.

    def say(self, text: str) -> None:
        with contextlib.suppress(OSError, ValueError):  # ValueError: its output was closed
            self.out(text)

    @contextlib.contextmanager
    def surviving(self, what: str) -> Iterator[None]:
        """An error in the block ends the block and nothing else. It is said once, and again only
        after it was over."""
        try:
            yield
        except Exception as error:
            if what not in self.troubles:
                kind = "" if isinstance(error, OSError) else f"{type(error).__name__}: "
                self.say(f"{what} failed, and goes on: {kind}{error}")
            self.troubles.add(what)
        else:
            self.troubles.discard(what)

    def _note(self) -> None:
        tasks = [*self.leaving.items(), *self.tasks.items()]
        with self.surviving("noting what runs"):
            running.record(
                self.records, {n: t.process.pid for n, t in tasks if t.process is not None}, self.folder
            )

    # What is to run.

    def load(self) -> None:
        """Read the descriptions again: new ones start, removed ones stop, changed ones count from
        their next start."""
        specs = {s.name: s for s in self.store.specs().values() if s.schedule or not self.timers_only}
        for name in [name for name in self.tasks if name not in specs]:
            task = self.tasks.pop(name)
            self.halt(task)
            if task.process is not None:
                self.leaving[name] = task
        for name, spec in specs.items():
            new = name not in self.tasks
            task = self.tasks.setdefault(name, Task(spec))
            task.spec = spec
            if new and spec.schedule is None and self.store.enabled(spec.service):
                self.want(task)

    def want(self, task: Task) -> None:
        """Start it as soon as it may, with a clean record."""
        task.wanted, task.failed, task.at, task.asked = True, False, 0, self.monotonic()
        task.starts.clear()

    def halt(self, task: Task) -> None:
        """Ask it to end, with everything it started."""
        task.wanted = False
        if task.process is not None and task.kill_at is None:
            self._signal(task, signal.SIGTERM)
            task.kill_at = self.monotonic() + STOPPING

    def _signal(self, task: Task, number: int) -> None:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(task.process.pid, number)

    # The loop's work.

    def step(self) -> float:
        """Do what is due; returns the seconds until something may be again."""
        now, soon = self.monotonic(), LOOK
        if self.bound and not session.alive(self.environ):
            self.ending = True
        for task in [*self.tasks.values(), *self.leaving.values()]:
            self._reap(task)
            if task.kill_at is not None and now >= task.kill_at:
                self._signal(task, signal.SIGKILL)
        self.leaving = {name: task for name, task in self.leaving.items() if task.process is not None}
        if self.ending:
            return soon
        if now >= self.trim_at:
            self.trim_at = now + TRIM
            # Every log there is: runit and dinit run the services, and cut nothing.
            for log in sorted((self.records / "log").glob("*.log")):
                with self.surviving(f"cutting {log.name}"):
                    logs.trim(log)
        for name, task in self.tasks.items():
            with self.surviving(f"looking after {name}"):
                soon = min(soon, self._look_after(task, now))
        return soon

    def _look_after(self, task: Task, now: float) -> float:
        if task.spec.schedule and task.process is None and not task.wanted and self._due(task):
            self.want(task)
        if not task.wanted or task.process is not None or task.spec.name in self.leaving:
            return LOOK
        if now < task.at:
            return max(0.05, task.at - now)
        if not self._ready(task, now):
            return 0.5
        self._start(task)
        return LOOK

    def _due(self, task: Task) -> bool:
        spec, wall = task.spec, self.clock()
        if not self.store.enabled(spec.timer):
            return False
        waited = self.session_at is not None and (
            self.monotonic() >= self.session_at + spec.schedule.after_session
        )
        if waited and spec.name not in self.greeted:
            return True
        last = self.stamps.get(spec.name)
        if last is None or last > wall + 60:
            # Its first night is the next one; and a clock that was ahead once must not hold it back.
            self._stamp(spec.name, wall)
            return False
        return last_time(spec.schedule, share(spec.name, spec.schedule.spread, self.machine), wall) > last

    def _stamp(self, name: str, wall: float) -> None:
        self.stamps[name] = wall
        with self.surviving("noting when the jobs ran"):
            state.write(self.records / "jobs.json", self.stamps)

    def _ready(self, task: Task, now: float) -> bool:
        """What it starts after is there. The network cannot be waited for from here: a program
        that needs it fails, and is started again."""
        if "pipewire" not in task.spec.after or now >= task.asked + PIPEWIRE:
            return True
        return session.pipewire(self._environment(task.spec))

    def _handed_over(self) -> dict[str, str]:
        """By a login that may have made the runtime folder after this was started."""
        later = session.runtime(self.environ, self.records)
        return session.handed_over(self.folder) or session.handed_over(later)

    def _environment(self, spec: Spec) -> dict[str, str]:
        handed = self._handed_over() if self.timers_only else {}
        return {**self.environ, **handed, **spec.environment}

    def _start(self, task: Task) -> None:
        spec, now = task.spec, self.monotonic()
        if spec.schedule:
            self._stamp(spec.name, self.clock())
            if self.session_at is not None:
                self.greeted.add(spec.name)
        task.starts.append(now)
        log = os.open(os.devnull, os.O_WRONLY)
        with self.surviving(f"opening the log of {spec.name}"):
            nothing, log = log, logs.open_log(self.records, spec.name)
            os.close(nothing)
        try:
            task.process = self.spawn(
                list(spec.program),
                env=self._environment(spec),
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                start_new_session=True,
            )
        except OSError as error:
            with contextlib.suppress(OSError):
                os.write(log, f"cannot start {spec.program[0]}: {error}\n".encode())
            self._ended(task, 127)
        else:
            task.since = self.clock()
            self._note()
        finally:
            os.close(log)

    def _reap(self, task: Task) -> None:
        if task.process is not None and (code := task.process.poll()) is not None:
            stopped = task.kill_at is not None
            task.process = task.kill_at = None
            self._note()
            if stopped:
                task.last_exit = code
            else:
                self._ended(task, code)

    def _ended(self, task: Task, code: int) -> None:
        """It ended by itself: start it again, or not, as its description says."""
        rule, now = task.spec.restart, self.monotonic()
        task.last_exit = code
        again = rule.when == "always" and not task.spec.schedule
        if code == 0 and not again:
            task.wanted = False
            return
        while task.starts and task.starts[0] < now - rule.within:
            task.starts.popleft()
        if rule.when == "no" or len(task.starts) >= rule.limit:
            task.wanted, task.failed = False, True
            self.say(f"{task.spec.name}: ended with exit status {code} and is not started again")
        else:
            task.at = now + rule.delay
            self.say(f"{task.spec.name}: ended with exit status {code}; started again in {rule.delay:g} s")

    # Requests.

    def answer(self, request: dict) -> dict:
        do, task = request.get("do"), self.tasks.get(str(request.get("name", "")))
        if do == "quit":
            self.ending = True
        elif do == "session":  # a login, on a system whose services outlive the session
            self.session_at, self.greeted = self.monotonic(), set()
        elif do == "reload":
            self.load()
        elif do != "status":
            if task is None or do not in ("start", "stop", "restart"):
                return {"ok": False}
            if do != "start":
                self.halt(task)
                self._wait(task)
                if task.process is not None:
                    return {"ok": False}
            if do != "stop" and task.process is None:
                self.want(task)
                self.step()
        return {
            "ok": True,
            "tasks": {
                name: {"active": t.active, "since": t.since, "last_exit": t.last_exit}
                for name, t in self.tasks.items()
            },
        }

    def _wait(self, *tasks: Task) -> None:
        """Until they have ended: asked first, and made to after STOPPING seconds. One that even that
        does not end, because it may not be signalled or hangs in the kernel, is left."""
        left = [task for task in tasks if task.process is not None]
        until = self.monotonic() + STOPPING + LEAVE
        while left:
            if self.monotonic() >= until:
                self.say(f"{', '.join(task.spec.name for task in left)} does not end; left running")
                return
            for task in left:
                if self.monotonic() >= task.kill_at:
                    self._signal(task, signal.SIGKILL)
                self._reap(task)
            left = [task for task in left if task.process is not None]
            if left:
                time.sleep(0.02)

    def end(self) -> None:
        """Stop everything: the session is over."""
        tasks = [*self.tasks.values(), *self.leaving.values()]
        for task in tasks:
            self.halt(task)
        self._wait(*tasks)

    def serve(self, server: socket.socket) -> None:
        """Until the session or the supervisor is told to end."""
        waker, wake = socket.socketpair()
        for end in (waker, wake):
            end.setblocking(False)
        before = signal.set_wakeup_fd(wake.fileno(), warn_on_full_buffer=False)
        try:
            while True:
                rest = AGAIN
                with self.surviving("the supervisor's own work"):
                    rest = self.step()
                if self.ending:
                    return
                ready, _, _ = select.select([server, waker], [], [], rest)
                if waker in ready:
                    waker.recv(4096)
                if server in ready:
                    with self.surviving("answering a request"):
                        self._serve_one(server)
        finally:
            signal.set_wakeup_fd(before)
            self.end()
            waker.close()
            wake.close()

    def _serve_one(self, server: socket.socket) -> None:
        with contextlib.suppress(OSError), server.accept()[0] as connection:
            connection.settimeout(2)
            reply = self.answer(control.receive(connection))
            connection.sendall(json.dumps(reply).encode() + b"\n")


@contextlib.contextmanager
def alone(folder: Path, patience: float = TAKE_OVER, end: bool = True):
    """Hold the supervisor's lock. One left from an earlier session is asked to end first (`end`);
    yields False when it does not."""
    fd = os.open(folder / "supervisor.lock", os.O_RDWR | os.O_CREAT, 0o600)
    until = time.monotonic() + patience
    asked = held = False
    try:
        while not held:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                held = True
            except BlockingIOError:
                if end and not asked:
                    asked = control.ask(folder, "quit") is not None
                if time.monotonic() >= until:
                    break
                time.sleep(0.05)
        yield held
    finally:
        os.close(fd)


def machine_id(environ: dict[str, str], path: Path = Path("/etc/machine-id")) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return f"{socket.gethostname()}:{environ.get('HOME', '')}"


def supervise(ctx, timers_only: bool = False) -> int:
    """The command. Ends with the session, or on SIGTERM, SIGINT and SIGHUP."""
    # The components' updaters are told what restarts their services.
    if not os.isatty(1):
        logs.attach(ctx.paths.state, OWN_LOG)
    environ = {**ctx.system.environ, **ctx.services.environment()}
    folder = session.private(session.runtime(environ, ctx.paths.state))
    ctx.paths.state.mkdir(parents=True, exist_ok=True)

    def told(text: str) -> None:
        ctx.out(text)
        sys.stdout.flush()  # a file keeps it back otherwise

    with alone(folder) as held:
        if not held:
            ctx.out("Another bigscreen-suite supervise is running and does not end.")
            return 1
        supervisor = Supervisor(
            Store(ctx.paths), ctx.paths.state, folder, environ, machine_id(environ), timers_only, told
        )

        def finish(number, frame) -> None:
            supervisor.ending = True

        for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            signal.signal(number, finish)
        signal.signal(signal.SIGCHLD, lambda number, frame: None)  # wakes the loop
        server = control.listen(folder)  # first: who asks now waits for the answer
        try:
            with supervisor.surviving("ending what an earlier supervisor left"):
                for name in running.end_left(ctx.paths.state, STOPPING):
                    supervisor.say(f"{name}: an earlier supervisor was killed and left it running; ended")
            supervisor._note()  # from now on every shell finds it
            supervisor.serve(server)
        finally:
            server.close()
            (folder / control.SOCKET).unlink(missing_ok=True)
    return 0
