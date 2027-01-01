"""The services' own logic: which backend, one description, and a supervisor whose clock and
programs are the test's (docs/contracts.md, section 19)."""

import json
import os
import signal
import socket
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from bigscreen_suite import probe, services, state
from bigscreen_suite.paths import Paths
from bigscreen_suite.services import control, logs, runner, running, session, supervisor, xdg
from bigscreen_suite.services import spec as specs
from bigscreen_suite.services.base import Backend
from bigscreen_suite.services.native import Dinit, Native, Runit
from bigscreen_suite.services.spec import Restart, Schedule, Spec, SpecError
from bigscreen_suite.services.store import Store
from bigscreen_suite.services.stored import Stored, exec_word, quoted
from bigscreen_suite.services.supervisor import Supervisor, last_time, share
from tests.fixtures.sessions import short_folder

HOUR = 3600


# Which one.


@pytest.mark.parametrize(
    ("init", "name"),
    [
        ({"user_manager": "systemd", "autostart": True}, "systemd-user"),
        ({"user_manager": None, "autostart": True}, "systemd-user"),
        ({}, "systemd-user"),
        ({"user_manager": "dinit", "autostart": True}, "dinit-user"),
        ({"user_manager": "runit", "service_dir": "/home/tv/service"}, "runit-user"),
        ({"user_manager": "runit", "service_dir": None, "autostart": True}, "xdg-supervisor"),
        ({"user_manager": "none", "autostart": True}, "xdg-supervisor"),
        ({"user_manager": "none", "autostart": False}, "none"),
        # systemd's own system, seen from a shell its user manager does not answer.
        ({"system": "systemd", "user_manager": "none", "autostart": True}, "systemd-user"),
        ({"system": "systemd", "user_manager": "none", "autostart": False}, "systemd-user"),
        (
            {"system": "systemd", "user_manager": "runit", "service_dir": "/home/tv/service"},
            "systemd-user",
        ),
    ],
)
def test_the_facts_choose_the_backend(init, name):
    facts = {"init": {key: probe.fact(value) for key, value in init.items()}}
    # The distribution's name is no part of it.
    facts["packaging"] = {"os_release": {"id": probe.fact("anything")}}
    assert services.choose(facts) == name


def test_the_interface_is_whole():
    ctx, component = object(), SimpleNamespace(timer="x-update.timer")
    calls = [
        ("unit", "x"),
        ("enable", "x"),
        ("disable", "x"),
        ("start", "x"),
        ("stop", "x"),
        ("restart", "x"),
        ("logs", "x"),
        ("adopt", component, True),
        ("release", component),
        ("install_suite", True),
        ("remove_suite",),
        ("created",),
        ("leave",),
    ]
    for name, *arguments in calls:
        with pytest.raises(NotImplementedError):
            getattr(Backend(ctx), name)(*arguments)
        for backend in services.BACKENDS.values():
            assert getattr(backend, name) is not getattr(Backend, name)
    base = Backend(ctx)
    assert base.needs_installer(component) and base.starts() == "" and base.prepare() is None
    assert base.command("enable", "x.timer") == "bigscreen-suite service enable x.timer"


# One description.


GOOD = {
    "schema": 1,
    "name": "plasma-glance",
    "program": ["/bin/x", "a b"],
    "environment": {"A": "1"},
    "restart": {"when": "always", "delay": 1.5, "limit": 3, "within": 9},
    "after": ["session", "pipewire"],
    "bus_name": "org.x",
    "later": "ignored",
}


def test_a_description_is_read_and_written():
    spec = specs.read(GOOD)
    assert (spec.service, spec.timer, spec.session) == ("plasma-glance.service", "plasma-glance.timer", True)
    assert spec.restart == Restart("always", 1.5, 3, 9)
    assert specs.read(json.loads(json.dumps(spec.as_json()))) == spec
    job = specs.read({"name": "x-update", "program": ["/x"], "schedule": {"at": "04:40", "spread": 60}})
    assert job.schedule == Schedule("04:40", 60, 120)
    assert specs.read(json.loads(json.dumps(job.as_json()))) == job


@pytest.mark.parametrize(
    "wrong",
    [
        {"name": "../x"},
        {"name": None},
        {"schema": 2},
        {"program": "x"},
        {"program": []},
        {"program": ["relative"]},
        {"program": ["/x", 3]},
        {"program": ["/x\ny"]},
        {"environment": {"A B": "1"}},
        {"environment": {"A": "1\n2"}},
        {"environment": ["A"]},
        {"restart": {"when": "sometimes"}},
        {"restart": {"delay": -1}},
        {"restart": {"limit": True}},
        {"restart": {"limit": 2.5}},
        {"restart": {"delay": float("nan")}},
        {"restart": {"delay": 86401}},
        {"restart": {"within": 10**400}},
        {"restart": {"limit": 10001}},
        {"schedule": {"at": "04:40", "spread": 1e300}},
        {"schedule": {"at": "04:40", "spread": 86401}},
        {"schedule": {"at": "04:40", "after_session": 86401}},
        {"restart": {"within": float("inf")}},
        {"after": ["breakfast"]},
        {"after": "session"},
        {"schedule": {"at": "25:00"}},
        {"schedule": {"at": "04:40", "spread": "x"}},
        {"schedule": 5},
        {"description": 5},
    ],
)
def test_a_description_with_something_wrong(wrong):
    with pytest.raises(SpecError):
        specs.read({**GOOD, **wrong})


def test_a_component_describes_its_own_services_only(tmp_path):
    path = tmp_path / "services.json"
    for text in ("{", "[]", '{"schema": 2, "services": []}', '{"schema": 1}'):
        path.write_text(text)
        with pytest.raises(SpecError):
            specs.shipped(path, "plasma-glance")
    path.write_text(json.dumps({"schema": 1, "services": [{**GOOD, "name": "plasma-ambient"}]}))
    with pytest.raises(SpecError, match="not a service of plasma-glance"):
        specs.shipped(path, "plasma-glance")


def test_words_for_other_files():
    assert quoted("it's") == "'it'\\''s'"
    assert exec_word('a "b" $c %d') == '"a \\\\"b\\\\" \\\\$c %%d"'


# What is kept.


@pytest.fixture
def paths(tmp_path) -> Paths:
    return Paths.from_environment({"HOME": str(tmp_path / "home")})


def test_the_store(paths):
    store = Store(paths)
    job = Spec("x-update", ("/x",), schedule=Schedule("04:40"))
    assert (store.specs(), store.enabled("x.service")) == ({}, False)
    store.put(Spec("x", ("/x",)))
    store.put(job)
    store.set_enabled("x.service", True)
    store.set_enabled("x-update.timer", True)
    (store.folder / "damaged.json").write_text("{")
    assert set(store.specs()) == {"x", "x-update"}
    store.drop(job)
    assert (store.enabled("x.service"), store.enabled("x-update.timer")) == (True, False)
    state.write(store.folder / "settings.json", {"enabled": 5})
    assert not store.enabled("x.service")
    store.remove()
    assert not store.folder.exists()


def test_a_log_that_cannot_be_kept_is_cut_all_the_same(tmp_path, monkeypatch):
    log = tmp_path / "x.log"
    log.write_bytes(b"x" * 20)

    def full(source, target):
        target.write_bytes(b"x")
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(logs.shutil, "copyfile", full)
    logs.trim(log, 10)
    assert log.read_bytes() == b""
    assert not (tmp_path / "x.log.1").exists(), "half of it would take the room"


def test_a_service_starts_without_its_log(tmp_path, monkeypatch):
    def full(*about):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(logs, "open_log", full)
    assert logs.attach(tmp_path, "x") == 2


def test_a_log_is_cut(tmp_path):
    fd = logs.open_log(tmp_path, "x")
    os.write(fd, b"x" * 20)
    logs.trim(logs.path(tmp_path, "x"), 10)
    os.write(fd, b"on")
    os.close(fd)
    assert logs.path(tmp_path, "x").read_bytes() == b"on"
    assert (tmp_path / "log/x.log.1").read_bytes() == b"x" * 20


# The session.


def test_a_session_is_there_while_its_socket_is(tmp_path, monkeypatch):
    environ = {"XDG_RUNTIME_DIR": str(tmp_path), "WAYLAND_DISPLAY": "wayland-0", "TERM": "x"}
    assert not session.alive(environ)
    (tmp_path / "wayland-0").touch()
    assert session.alive(environ)
    assert session.alive({"WAYLAND_DISPLAY": str(tmp_path / "wayland-0")})
    assert session.display({"WAYLAND_DISPLAY": "wayland-0"}) is None
    folder = session.runtime(environ, tmp_path)
    session.hand_over(environ, folder)
    assert "TERM" not in session.handed_over(folder)
    assert session.handed_over(folder)["WAYLAND_DISPLAY"] == "wayland-0"
    (tmp_path / "wayland-0").unlink()
    assert session.handed_over(folder) == {}
    # Without the variable, the folder every login has; and one only when it is this user's.
    monkeypatch.setattr(session, "LOGINS", tmp_path / "logins")
    assert session.runtime({}, tmp_path) == tmp_path / "run"
    own = tmp_path / "logins" / str(os.getuid())
    own.mkdir(parents=True)
    assert session.runtime({}, tmp_path) == own / "bigscreen-suite"
    assert session.runtime({"XDG_RUNTIME_DIR": "/x"}, tmp_path) == Path("/x/bigscreen-suite")
    monkeypatch.setattr(session.os, "getuid", lambda: own.stat().st_uid + 1)
    (tmp_path / "logins" / str(own.stat().st_uid + 1)).mkdir()
    assert session.runtime({}, tmp_path) == tmp_path / "run"


# Times.


def test_every_computer_has_its_own_share_and_keeps_it():
    shares = {share("x", 1800, f"machine-{n}") for n in range(50)}
    assert len(shares) > 40 and all(0 <= s < 1800 for s in shares)
    assert share("x", 1800, "a") == share("x", 1800, "a") != share("y", 1800, "a")
    assert share("x", 0, "a") == 0


@pytest.fixture
def berlin(monkeypatch):
    monkeypatch.setenv("TZ", "Europe/Berlin")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def test_the_last_time_a_job_was_due(berlin):
    schedule = Schedule("04:40")

    def at(*moment) -> float:
        return datetime(*moment).timestamp()

    assert last_time(schedule, 600, at(2026, 6, 10, 12)) == at(2026, 6, 10, 4, 50)
    assert last_time(schedule, 600, at(2026, 6, 10, 4, 45)) == at(2026, 6, 9, 4, 50)
    # Nights an hour shorter and longer: still at 04:40 by the clock on the wall.
    assert last_time(schedule, 0, at(2026, 3, 29, 12)) == at(2026, 3, 29, 4, 40)
    assert last_time(schedule, 0, at(2026, 10, 25, 12)) == at(2026, 10, 25, 4, 40)
    assert last_time(Schedule("02:30"), 0, at(2026, 3, 29, 12)) < at(2026, 3, 29, 12)


# The supervisor.


class Program:
    """What the supervisor started, ending when the test says so."""

    pid = -1  # never a real process: signals are caught by `World`

    def __init__(self) -> None:
        self.code: int | None = None

    def poll(self) -> int | None:
        return self.code


class World:
    def __init__(self, folder: Path, monkeypatch) -> None:
        self.folder = folder
        self.store = Store(Paths.from_environment({"HOME": str(folder / "home")}))
        self.now, self.wall = 1000.0, datetime(2026, 6, 10, 20, 0).timestamp()
        self.started: list[tuple[str, Program, dict]] = []
        self.signals: list[int] = []
        self.said: list[str] = []
        self.stubborn = False
        self.environ = {"XDG_RUNTIME_DIR": str(folder), "WAYLAND_DISPLAY": "wayland-0"}
        (folder / "wayland-0").touch()
        monkeypatch.setattr(supervisor.os, "killpg", self.kill)
        monkeypatch.setattr(supervisor.time, "sleep", self.pass_time)

    def kill(self, pid: int, number: int) -> None:
        self.signals.append(number)
        if number == signal.SIGKILL or not self.stubborn:
            for _, program, _ in self.started:
                if program.code is None:
                    program.code = -number

    def spawn(self, argv, env, **options) -> Program:
        if argv[0] == "/missing":
            raise FileNotFoundError(argv[0])
        program = Program()
        self.started.append((argv[0], program, env))
        return program

    def pass_time(self, seconds: float) -> None:
        self.now += seconds
        self.wall += seconds

    def supervisor(self, timers_only: bool = False) -> Supervisor:
        return Supervisor(
            self.store,
            self.folder / "state",
            self.folder / "run",
            self.environ,
            "machine",
            timers_only,
            self.said.append,
            lambda: self.wall,
            lambda: self.now,
            self.spawn,
        )

    def add(self, spec: Spec) -> Spec:
        self.store.put(spec)
        self.store.set_enabled(spec.timer if spec.schedule else spec.service, True)
        return spec

    def names(self) -> list[str]:
        return [name for name, _, _ in self.started]

    def run(self, one: Supervisor, seconds: float) -> None:
        """Let time pass as the loop would."""
        end = self.now + seconds
        while self.now < end:
            self.pass_time(min(one.step(), end - self.now) or 0.05)
        one.step()


@pytest.fixture
def world(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


def job(**about) -> Spec:
    schedule = Schedule(**{"at": "04:40", "spread": 0, "after_session": 120, **about})
    return Spec("x-update", ("/job",), restart=Restart("on-failure", 600, 3, 7200), schedule=schedule)


def test_a_service_that_ends_is_started_again_and_not_for_ever(world):
    world.add(Spec("x", ("/x",), restart=Restart("on-failure", 2, 3, 60)))
    one = world.supervisor()
    one.step()
    assert one.tasks["x"].active == "active"
    for _ in range(3):
        world.started[-1][1].code = 9
        one.step()
        assert one.tasks["x"].active in ("inactive", "failed")
        world.run(one, 2)
    assert world.names() == ["/x"] * 3
    assert one.tasks["x"].active == "failed"
    assert world.said == ["x: ended with exit status 9; started again in 2 s"] * 2 + [
        "x: ended with exit status 9 and is not started again"
    ]
    # Asked for, it gets a clean record.
    assert one.answer({"do": "start", "name": "x"})["tasks"]["x"]["active"] == "active"


def test_failures_far_apart_do_not_add_up(world):
    world.add(Spec("x", ("/x",), restart=Restart("on-failure", 2, 2, 60)))
    one = world.supervisor()
    one.step()
    for _ in range(5):
        world.run(one, 100)
        world.started[-1][1].code = 1
        world.run(one, 5)
    assert one.tasks["x"].active == "active"


@pytest.mark.parametrize(
    ("when", "code", "again"),
    [("on-failure", 0, 1), ("on-failure", 1, 2), ("always", 0, 2), ("no", 1, 1), ("no", 0, 1)],
)
def test_when_it_is_started_again(world, when, code, again):
    world.add(Spec("x", ("/x",), restart=Restart(when, 1, 5, 60)))
    one = world.supervisor()
    one.step()
    world.started[-1][1].code = code
    world.run(one, 3)
    assert len(world.started) == again
    assert one.tasks["x"].last_exit == code


def test_a_program_that_is_not_there(world):
    world.add(Spec("x", ("/missing",), restart=Restart("no")))
    one = world.supervisor()
    one.step()
    assert (one.tasks["x"].active, one.tasks["x"].last_exit) == ("failed", 127)
    assert "cannot start /missing" in logs.path(world.folder / "state", "x").read_text()


def test_pipewire_is_waited_for_and_not_for_ever(world):
    world.add(Spec("x", ("/x",), after=("pipewire",)))
    one = world.supervisor()
    world.run(one, 5)
    assert world.started == []
    (world.folder / "pipewire-0").touch()
    one.step()
    assert world.names() == ["/x"]
    (world.folder / "pipewire-0").unlink()
    one.answer({"do": "restart", "name": "x"})
    world.run(one, 31)
    assert world.names() == ["/x", "/x"]


def test_a_job_runs_after_the_login_and_every_night(world):
    world.add(job())
    one = world.supervisor()
    world.run(one, 100)
    assert world.started == [], "its first night has not been yet"
    world.run(one, 30)
    assert world.names() == ["/job"]
    world.started[-1][1].code = 0
    world.run(one, 8 * HOUR)
    assert world.names() == ["/job"], "20:00 to 04:02"
    world.run(one, 1 * HOUR)
    assert world.names() == ["/job"] * 2
    world.started[-1][1].code = 0
    world.run(one, 24 * HOUR)
    assert len(world.started) == 3


def test_a_night_that_was_missed_is_made_up_for(world):
    world.add(job(after_session=10 * HOUR))
    state.write(world.folder / "state/jobs.json", {"x-update": world.wall - 30 * HOUR, "odd": "x"})
    one = world.supervisor()
    one.step()
    assert world.names() == ["/job"]
    world.started[-1][1].code = 0
    # The computer slept through the night: the wall clock went on, the other one did not.
    world.wall += 12 * HOUR
    one.step()
    one.step()
    assert world.names() == ["/job"] * 2


def test_a_clock_that_was_ahead_holds_nothing_back(world):
    world.add(job(after_session=24 * HOUR))
    state.write(world.folder / "state/jobs.json", {"x-update": world.wall + 400 * 24 * HOUR})
    one = world.supervisor()
    world.run(one, 12 * HOUR)
    assert world.names() == ["/job"]


def test_a_job_that_fails_is_tried_again_a_few_times(world):
    world.add(job())
    one = world.supervisor()
    world.run(one, 121)
    for expected in (2, 3, 3):
        world.started[-1][1].code = 75
        world.run(one, 601)
        assert len(world.started) == expected
    assert one.tasks["x-update"].active == "failed"
    world.run(one, 9 * HOUR)
    assert len(world.started) == 4, "and the next night all the same"


def test_a_job_whose_updates_are_off_runs_only_when_asked(world):
    world.add(job())
    world.store.set_enabled("x-update.timer", False)
    one = world.supervisor()
    world.run(one, 48 * HOUR)
    assert world.started == []
    assert one.answer({"do": "start", "name": "x-update"})["ok"]
    assert world.names() == ["/job"]
    # Asked twice, it runs once.
    one.answer({"do": "start", "name": "x-update"})
    assert world.names() == ["/job"]


def test_what_changes_while_it_runs(world):
    world.add(Spec("x", ("/x",)))
    one = world.supervisor()
    one.step()
    world.add(Spec("y", ("/y",)))
    world.add(Spec("x", ("/x2",)))
    one.answer({"do": "reload"})
    one.step()
    assert world.names() == ["/x", "/y"], "a changed one goes on until it is restarted"
    one.answer({"do": "restart", "name": "x"})
    assert world.names() == ["/x", "/y", "/x2"]
    world.stubborn = True
    world.store.drop(Spec("x", ("/x",)))
    one.answer({"do": "reload"})
    assert "x" not in one.answer({"do": "status"})["tasks"]
    world.add(Spec("x", ("/x3",)))
    one.answer({"do": "reload"})
    world.run(one, 5)
    assert "/x3" not in world.names(), "the one that is ending goes first"
    world.run(one, 6)
    assert signal.SIGKILL in world.signals
    assert "/x3" in world.names()


def test_requests_it_does_not_know(world):
    one = world.supervisor()
    for request in ({}, {"do": "dance"}, {"do": "start", "name": "x"}, {"name": 5}):
        assert one.answer(request) == {"ok": False}


def test_stopping_what_does_not_want_to(world):
    world.add(Spec("x", ("/x",)))
    world.stubborn = True
    one = world.supervisor()
    one.step()
    before = world.now
    one.answer({"do": "stop", "name": "x"})
    assert world.signals == [signal.SIGTERM, signal.SIGKILL]
    assert world.now - before >= supervisor.STOPPING
    assert one.tasks["x"].active == "inactive"


def test_it_ends_with_the_session(world):
    world.add(Spec("x", ("/x",)))
    one = world.supervisor()
    one.step()
    (world.folder / "wayland-0").unlink()
    one.step()
    assert one.ending
    one.end()
    assert world.signals == [signal.SIGTERM]


@pytest.mark.parametrize("timers_only", [False, True])
def test_logs_are_cut_while_it_runs(world, timers_only):
    """Also those of the services runit or dinit runs, and its own."""
    world.add(Spec("x", ("/x",)))
    one = world.supervisor(timers_only)
    folder = world.folder / "state/log"
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("x", supervisor.OWN_LOG):
        (folder / f"{name}.log").write_bytes(b"x" * (logs.LIMIT + 1))
    world.run(one, supervisor.TRIM + 1)
    for name in ("x", supervisor.OWN_LOG):
        assert (folder / f"{name}.log").stat().st_size == 0
        assert (folder / f"{name}.log.1").stat().st_size == logs.LIMIT + 1


def test_a_full_disk_ends_nothing(world, monkeypatch):
    full = OSError(28, "No space left on device")

    def fails(*about, **more):
        raise full

    world.add(Spec("x", ("/x",), restart=Restart("always", 1, 100, 60)))
    world.add(job())
    (world.folder / "state/log").mkdir(parents=True)
    (world.folder / "state/log/old.log").touch()
    with monkeypatch.context() as broken:
        broken.setattr(state, "write", fails)
        broken.setattr(logs, "open_log", fails)
        broken.setattr(logs, "trim", fails)
        one = world.supervisor()
        world.run(one, 130)
        world.started[0][1].code = 1
        world.run(one, 5)
    assert world.names() == ["/x", "/job", "/x"], "the job once, and the service again"
    assert one.tasks["x"].active == "active" and not one.ending
    troubles = [line for line in world.said if "No space left on device" in line]
    assert len(troubles) == len(set(troubles)) >= 3, "each said once"
    # Said again when it comes back after it was over.
    world.run(one, supervisor.TRIM + 1)
    monkeypatch.setattr(logs, "trim", fails)
    world.said.clear()
    world.run(one, supervisor.TRIM * 3)
    assert len(world.said) == 1


def test_nowhere_to_say_it(world, monkeypatch):
    world.add(Spec("x", ("/missing",), restart=Restart("on-failure", 1, 2, 60)))
    one = world.supervisor()

    def fails(text):
        raise OSError(28, "No space left on device")

    one.out = fails
    world.run(one, 5)
    assert one.tasks["x"].active == "failed"


def test_a_step_that_fails_is_not_the_last(monkeypatch):
    with short_folder() as folder:
        ctx = _ctx(folder, said := [])
        (folder / "wayland-0").touch()
        one = Supervisor(Store(ctx.paths), folder, folder, ctx.system.environ, "m", out=said.append)
        steps = []

        def step() -> float:
            steps.append(1)
            if len(steps) < 3:
                raise OSError(5, "Input/output error")
            one.ending = True
            return 0

        one.step = step
        monkeypatch.setattr(supervisor, "AGAIN", 0.01)
        with control.listen(folder) as server:
            one.serve(server)
        assert len(steps) == 3
        assert said == ["the supervisor's own work failed, and goes on: [Errno 5] Input/output error"]


def test_no_error_is_the_loops_last(world, monkeypatch):
    """Also one nobody thought of, and one service's is not another's."""
    world.add(Spec("a", ("/a",)))
    world.add(Spec("b", ("/b",)))
    world.add(job())
    one = world.supervisor()
    start = one._start

    def fails(task):
        if task.spec.name == "a":
            raise OverflowError("date value out of range")
        start(task)

    monkeypatch.setattr(one, "_start", fails)
    world.run(one, 60)
    assert world.names() == ["/b"] and not one.ending
    (line,) = [line for line in world.said if "OverflowError" in line]
    assert line == "looking after a failed, and goes on: OverflowError: date value out of range"


def test_a_request_that_fails_is_not_the_last(monkeypatch):
    with short_folder() as folder:
        ctx = _ctx(folder, said := [])
        (folder / "wayland-0").touch()
        one = Supervisor(Store(ctx.paths), folder, folder, ctx.system.environ, "m", out=said.append)
        answer = one.answer

        def fails(request):
            if request["do"] == "status":
                raise RuntimeError("no")
            return answer(request)

        one.answer = fails
        with control.listen(folder) as server:
            thread = threading.Thread(target=one.serve, args=(server,))
            monkeypatch.setattr(supervisor.signal, "set_wakeup_fd", lambda fd, **k: -1)
            thread.start()
            assert control.ask(folder, "status") == {}
            assert control.ask(folder, "quit")["ok"]
            thread.join(30)
        assert said == ["answering a request failed, and goes on: RuntimeError: no"]


def test_a_program_nobody_may_end(world, monkeypatch):
    world.add(Spec("x", ("/x",)))
    one = world.supervisor()
    one.step()

    def refused(pid, number):
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(supervisor.os, "killpg", refused)
    before = world.now
    for do in ("stop", "restart"):
        assert one.answer({"do": do, "name": "x"})["ok"] is False
    assert world.now - before < 60 and world.names() == ["/x"]
    assert "x does not end" in world.said[0]
    one.end()


def test_stamps_that_are_no_times(world):
    world.add(job())
    (world.folder / "state").mkdir()
    (world.folder / "state/jobs.json").write_text('{"x-update": NaN, "y": Infinity, "z": "1", "w": 5}')
    assert world.supervisor().stamps == {"w": 5}


# What a supervisor that was killed left.


@pytest.fixture
def sleeper():
    process = subprocess.Popen(["sleep", "60"], start_new_session=True)
    yield process
    process.kill()
    process.wait()


def test_only_the_recorded_program_itself_is_ended(tmp_path, sleeper, monkeypatch):
    pid, me = sleeper.pid, running.identity(os.getpid())
    assert running.identity(pid) and running.identity(pid) == running.identity(pid)
    gone = {"pid": 2**22 + 1, "id": "x"}

    def left(child: dict, supervisor_: dict = gone) -> list[str]:
        state.write(tmp_path / running.FILE, {"supervisor": supervisor_, "programs": {"x": child}})
        return running.end_left(tmp_path, 5)

    assert left({"pid": pid, "id": "another boot, or another time"}) == [], "its number is another's now"
    assert left(gone) == []
    for damaged in ({}, {"pid": "1", "id": "x"}, {"pid": 0, "id": ""}, "x"):
        assert left(damaged) == []
    mine = {"pid": pid, "id": running.identity(pid)}
    parent = {"pid": os.getppid(), "id": running.identity(os.getppid())}
    assert left(mine, parent) == [], "its supervisor lives, elsewhere"
    assert sleeper.poll() is None
    threading.Thread(target=sleeper.wait, daemon=True).start()  # as process 1 would
    assert left(mine, {"pid": os.getpid(), "id": me}) == ["x"]
    assert sleeper.wait(5) == -signal.SIGTERM
    assert state.read(tmp_path / running.FILE) == {}


def test_where_the_supervisor_is(tmp_path, monkeypatch):
    assert running.where(tmp_path) is None and not running.away(tmp_path)
    running.record(tmp_path, {}, tmp_path / "there")
    assert running.where(tmp_path) == tmp_path / "there"
    noted = state.read(tmp_path / running.FILE)["supervisor"]

    def note(**about) -> None:
        state.write(tmp_path / running.FILE, {"supervisor": {**noted, **about}})

    note(id="ended")
    assert running.where(tmp_path) is None and not running.away(tmp_path)
    monkeypatch.setattr(running, "space", lambda: "boot pid:[2]")
    for where, away in (
        ("boot pid:[1]", True),
        ("other pid:[1]", False),
        ("boot pid:[2]", False),
        (5, False),
    ):
        note(id="x", space=where)
        assert running.away(tmp_path) is away
    note(folder=5)
    assert running.where(tmp_path) is None


def test_the_space_of_numbers(tmp_path):
    assert running.space(tmp_path) == ""
    (tmp_path / "sys/kernel/random").mkdir(parents=True)
    (tmp_path / "sys/kernel/random/boot_id").write_text("boot\n")
    (tmp_path / "self/ns").mkdir(parents=True)
    (tmp_path / "self/ns/pid").symlink_to("pid:[7]")
    assert running.space(tmp_path) == "boot pid:[7]"


def test_one_that_does_not_want_to_end(tmp_path):
    process = subprocess.Popen(
        ["sh", "-c", "trap '' TERM; echo x; while :; do sleep 0.1; done"],
        start_new_session=True,
        stdout=subprocess.PIPE,
    )
    process.stdout.read(1)
    entry = {"pid": process.pid, "id": running.identity(process.pid)}
    state.write(tmp_path / running.FILE, {"programs": {"x": entry}})
    threading.Thread(target=process.wait, daemon=True).start()
    assert running.end_left(tmp_path, 0.3) == ["x"]
    assert process.wait(5) == -signal.SIGKILL
    process.stdout.close()


def test_the_identity_from_proc(tmp_path):
    for name in ("7", "self"):
        (tmp_path / name).mkdir()
    (tmp_path / "7/stat").write_text("7 (a ) b) S 1 " + " ".join(str(n) for n in range(5, 60)))
    (tmp_path / "sys/kernel/random").mkdir(parents=True)
    (tmp_path / "sys/kernel/random/boot_id").write_text("boot\n")
    assert running.identity(7, tmp_path) == "boot 22"
    (tmp_path / "7/stat").write_text("7 (a) Z 1 " + " ".join(str(n) for n in range(5, 60)))
    assert running.identity(7, tmp_path) == "", "it has ended"
    assert running.identity(8, tmp_path) == ""


def test_the_identity_without_proc(tmp_path, monkeypatch):
    said = "Ss   Thu Dec 31 10:00:00 2026\n"
    monkeypatch.setattr(running.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=said))
    assert running.identity(7, tmp_path) == "Thu Dec 31 10:00:00 2026"
    said = "Z    Thu Dec 31 10:00:00 2026\n"
    assert running.identity(7, tmp_path) == ""

    def missing(*about, **more):
        raise FileNotFoundError("ps")

    monkeypatch.setattr(running.subprocess, "run", missing)
    assert running.identity(7, tmp_path) == ""


def test_the_jobs_alone_under_runit_and_dinit(world):
    world.add(Spec("x", ("/x",)))
    world.add(job())
    one = world.supervisor(timers_only=True)
    world.run(one, 300)
    assert world.started == [], "no session yet, and the service is not its own"
    session.hand_over({**world.environ, "ONLY": "here"}, world.folder / "run")
    one.answer({"do": "session"})
    world.run(one, 121)
    assert world.names() == ["/job"]
    assert world.started[0][2]["ONLY"] == "here"
    (world.folder / "wayland-0").unlink()
    world.run(one, 10)
    assert not one.ending, "it outlives the session"


# The socket and the lock.


def test_a_request_that_is_no_request():
    for data, value in ((b"x\n", {}), (b"[1]\n", {}), (b'{"do": "status"}\n', {"do": "status"})):
        ours, theirs = socket.socketpair()
        with ours, theirs:
            theirs.sendall(data)
            assert control.receive(ours) == value


def test_two_supervisors(monkeypatch):
    monkeypatch.setattr(supervisor, "TAKE_OVER", 0.2)
    with short_folder() as folder:
        with supervisor.alone(folder) as first:
            assert first
            with supervisor.alone(folder, 0.2) as second:
                assert not second
        with supervisor.alone(folder) as third:
            assert third


def _ctx(folder: Path, said: list[str]):
    environ = {"HOME": str(folder), "XDG_RUNTIME_DIR": str(folder), "WAYLAND_DISPLAY": "wayland-0"}
    return SimpleNamespace(
        paths=Paths.from_environment(environ),
        system=SimpleNamespace(environ=environ),
        out=said.append,
        services=SimpleNamespace(environment=lambda: {"BIGSCREEN_SERVICE_BACKEND": "test"}),
    )


def test_the_command_serves_until_it_is_told_to_end(monkeypatch, sleeper):
    handlers, wakers = {}, []
    monkeypatch.setattr(logs.os, "dup2", lambda fd, stream: None)
    monkeypatch.setattr(supervisor.signal, "signal", lambda n, f: handlers.update({n: f}))
    monkeypatch.setattr(supervisor.signal, "set_wakeup_fd", lambda fd, **k: wakers.append(fd) or -1)
    with short_folder() as folder:
        ctx, said, codes = _ctx(folder, said := []), said, []
        (folder / "wayland-0").touch()
        runtime = folder / "bigscreen-suite"
        left = {"pid": sleeper.pid, "id": running.identity(sleeper.pid)}
        state.write(ctx.paths.state / running.FILE, {"programs": {"x": left}})
        threading.Thread(target=sleeper.wait, daemon=True).start()
        for end in (lambda: control.ask(runtime, "quit"), lambda: handlers[signal.SIGTERM](15, None)):
            thread = threading.Thread(target=lambda: codes.append(supervisor.supervise(ctx)))
            thread.start()
            while control.ask(runtime, "status") is None:
                time.sleep(0.02)
            handlers[signal.SIGCHLD](0, None)
            os.write(wakers[-1], b"x")  # as a signal does
            end()
            thread.join(30)
        assert codes == [0, 0]
        assert said == ["x: an earlier supervisor was killed and left it running; ended"]
        assert not (runtime / "supervisor.sock").exists()
        monkeypatch.setattr(supervisor, "alone", lambda folder: _held())
        assert supervisor.supervise(ctx) == 1
        assert said[-1] == "Another bigscreen-suite supervise is running and does not end."


class _held:
    def __enter__(self) -> bool:
        return False

    def __exit__(self, *about) -> None:
        pass


def test_which_computer_this_is(tmp_path):
    (tmp_path / "id").write_text("abc\n")
    assert supervisor.machine_id({}, tmp_path / "id") == "abc"
    assert supervisor.machine_id({"HOME": "/h"}, tmp_path / "none").endswith(":/h")


class _Sv:
    """runit's `sv` for one service. As in its source, `-w` makes `up` wait too, until it sees the
    program run, which it never does for one that ends at once."""

    def __init__(self, *said: str) -> None:
        self.said, self.verbs = list(said), []

    def quiet(self, argv: list[str]) -> int:
        self.verbs.append(argv[-2])
        return 1 if "-w" in argv and argv[-2] == "up" else 0

    def output(self, argv: list[str]) -> str:
        return self.said.pop(0) if len(self.said) > 1 else self.said[0]


@pytest.mark.parametrize(
    "said",
    [
        ("down: /x: 0s, normally up", "down: /x: 1s, normally up, want up"),
        ("down: /x: 0s, normally up", "run: /x: (pid 7) 0s"),
        ("finish: /x: (pid 8) 0s",),
    ],
)
def test_runit_starts_a_program_that_ends_at_once(tmp_path, said):
    ctx = _ctx(tmp_path, [])
    ctx.system.quiet, ctx.system.output = (sv := _Sv(*said)).quiet, sv.output
    runit = Runit(ctx)
    assert runit._begin_service(Spec("x", ("/x",))) == 0
    assert sv.verbs == ["up"]
    assert len(sv.said) == 1, "not before runsv has taken it"


def test_runit_is_done_when_the_program_has_ended_for_good(tmp_path):
    ctx, x = _ctx(tmp_path, []), Spec("x", ("/x",))
    runit, sv = Runit(ctx), _Sv("down: /x: 1s, normally up")
    ctx.system.output = sv.output
    ctx.system.quiet = lambda argv: state.write(runit._ends(x), {"ends": [1], "failed": True}) or 0
    assert runit._begin_service(x) == 0


def test_runit_that_does_not_take_a_service_up(tmp_path, monkeypatch):
    ctx, x = _ctx(tmp_path, []), Spec("x", ("/x",))
    runit, sv = Runit(ctx), _Sv("down: /x: 1s, normally up")
    ctx.system.quiet, ctx.system.output = sv.quiet, sv.output
    monkeypatch.setattr(runit, "patience", 0.15)
    assert runit._begin_service(x) == 1
    ctx.system.quiet = lambda argv: 1  # runsv is not there
    assert runit._begin_service(x) == 1


# `run NAME`.


def test_what_runit_and_dinit_start(monkeypatch):
    ran, streams = [], []
    monkeypatch.setattr(logs.os, "dup2", lambda fd, stream: streams.append(stream))
    with short_folder() as folder:
        said: list[str] = []
        ctx = _ctx(folder, said)
        ctx.system.environ.pop("WAYLAND_DISPLAY")
        store, runtime = Store(ctx.paths), folder / "bigscreen-suite"
        assert runner.run(ctx, "x") == 1
        store.put(Spec("x", ("/x", "a"), environment={"MINE": "1"}, after=("session", "pipewire")))
        waited = []

        def sleep(seconds: float) -> None:
            waited.append((runtime / "waiting-x").exists())
            if len(waited) == 2:
                (folder / "wayland-7").touch()
                session.hand_over({"XDG_RUNTIME_DIR": str(folder), "WAYLAND_DISPLAY": "wayland-7"}, runtime)
            if len(waited) == 4:
                (folder / "pipewire-0").touch()

        assert runner.run(ctx, "x", lambda *a: ran.append(a), sleep) == 127
        ((program, argv, environ),) = ran
        assert (program, argv) == ("/x", ["/x", "a"])
        assert (environ["MINE"], environ["WAYLAND_DISPLAY"]) == ("1", "wayland-7")
        assert environ["BIGSCREEN_SERVICE_BACKEND"] == "test"
        assert waited == [True] * 4 and not (runtime / "waiting-x").exists()
        assert streams == [1, 2]
        (folder / "pipewire-0").unlink()
        ran.clear()
        runner.run(ctx, "x", lambda *a: ran.append(a), lambda s: None)
        assert len(ran) == 1, "without PipeWire in the end"

        def missing(*about):
            raise FileNotFoundError("/x")

        store.put(Spec("x", ("/x",)))
        assert runner.run(ctx, "x", missing) == 127
        assert "cannot start /x" in logs.path(ctx.paths.state, "x").read_text()


def test_a_supervisor_that_says_yes_and_stays_is_not_waited_for_for_ever(tmp_path, monkeypatch):
    dinit, asked = Dinit(_ctx(tmp_path, [])), []
    monkeypatch.setattr(dinit, "patience", 0.1)
    monkeypatch.setattr(dinit, "ask", lambda do, name="": asked.append(do) or {"ok": True})
    assert dinit._quit()
    assert asked[0] == "quit" and asked.count("quit") == 1 and len(asked) > 2


def test_a_full_disk_is_no_question_of_owners(tmp_path):
    said = []
    dinit = Dinit(_ctx(tmp_path, said))
    with dinit._saying(Spec("x", ("/x",))):
        raise OSError(28, "No space left on device", str(dinit._place() / "x"))
    assert said[0] == f"x: {dinit._place()} cannot be written: No space left on device"
    assert "chown" not in "".join(said)


def test_what_a_stored_backend_must_have(tmp_path):
    ctx = _ctx(tmp_path, [])
    item = Spec("x", ("/x",))
    for name in ("_state", "_start", "_stop", "_restart"):
        with pytest.raises(NotImplementedError):
            getattr(Stored(ctx), name)(item)
    with pytest.raises(NotImplementedError):
        Stored(ctx)._linked(item, True)
    for name in ("_raw_state", "_write", "_here"):
        with pytest.raises(NotImplementedError):
            getattr(Native(ctx), name)(item)
    with pytest.raises(NotImplementedError):
        Native(ctx)._begin_service(item)
    with pytest.raises(NotImplementedError):
        Native(ctx)._place()
    for name in ("_written", "_begin", "_finish"):
        with pytest.raises(NotImplementedError):
            getattr(Stored(ctx), name)()


def test_a_supervisor_gets_time_to_end(tmp_path, monkeypatch):
    environ = {"HOME": str(tmp_path), "XDG_RUNTIME_DIR": str(tmp_path)}
    ctx = SimpleNamespace(paths=Paths.from_environment(environ), system=SimpleNamespace(environ=environ))
    backend, asked = xdg.Xdg(ctx), []
    answers = iter([{"ok": True}, {"ok": True}, {"ok": True}, None])
    monkeypatch.setattr(backend, "ask", lambda do: (asked.append(do), next(answers))[1])
    monkeypatch.setattr(xdg.time, "sleep", lambda seconds: None)
    backend._finish()
    assert asked == ["quit", "status", "status", "status"]
