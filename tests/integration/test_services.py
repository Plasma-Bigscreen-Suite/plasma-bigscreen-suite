"""The whole life of an installation with services that really run (docs/contracts.md, section 19).

The released program and get.sh, fake components whose releases know of other service managers, and
real processes under whatever keeps them here: install, install again, log out and in, a nightly
update, an upgrade, one that fails and is undone, status, doctor and uninstall.

By itself it uses the supervisor, in a private HOME with recorded facts, and needs nothing. In
tests/platforms (docs/testing.md) the real probe looks, and where a service manager runs for the person
(tests/platforms/services.sh prepares it) it is their own HOME:

    SERVICES_BACKEND   the backend the suite must choose there
    SERVICES_RELOGIN   the command that ends and starts the user's service manager
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from bigscreen_suite import probe
from tests.fixtures import platforms, releases, sessions
from tests.fixtures.releases import ORGANIZATION, ReleaseServer
from tests.integration.test_install import LINE, SUITE, build, publish_suite

BACKEND = os.environ.get("SERVICES_BACKEND", "xdg-supervisor")
REAL = "SERVICES_BACKEND" in os.environ
COMPONENTS = list(releases.ENTRY)


class Television:
    def __init__(self, root: Path, server: ReleaseServer) -> None:
        self.root, self.server = root, server
        self.env = releases.television(root, server)
        if REAL:
            del self.env["BIGSCREEN_PROBE_FACTS"]  # it looks for itself
            self.env["PATH"] = os.environ["PATH"]
        else:
            facts = platforms.look("neon")["facts"]
            facts["init"].update(
                system=probe.fact("openrc"), user_manager=probe.fact("none"), autostart=probe.fact(True)
            )
            (root / "facts.json").write_text(json.dumps({"schema": 1, "facts": facts}))
            self.env["BIGSCREEN_PROBE_FACTS"] = str(root / "facts.json")
        if "XDG_RUNTIME_DIR" in os.environ and REAL:  # a service manager that knows this person
            for name in ("HOME", "XDG_RUNTIME_DIR"):
                self.env[name] = os.environ[name]
            for name, folder in (("DATA", ".local/share"), ("CONFIG", ".config"), ("STATE", ".local/state")):
                self.env[f"XDG_{name}_HOME"] = f"{self.env['HOME']}/{folder}"
        if "BIGSCREEN_SUITE_SERVICE_BACKEND" in os.environ:
            self.env["BIGSCREEN_SUITE_SERVICE_BACKEND"] = os.environ["BIGSCREEN_SUITE_SERVICE_BACKEND"]
        self.home = Path(self.env["HOME"])
        self.env["PATH"] = f"{self.home}/.local/bin:{self.env['PATH']}"
        self.env["WAYLAND_DISPLAY"] = "wayland-0"
        self.session = sessions.Session(self.env)
        self.line = LINE.format(url=server.url, org=ORGANIZATION, repo=SUITE)

    def run(self, command: str, code: int | None = 0) -> str:
        done = subprocess.run(
            ["sh", "-c", command], env=self.env, capture_output=True, text=True, timeout=300
        )
        print(f"$ {command}\n{done.stdout}{done.stderr}[{done.returncode}]")
        assert code is None or done.returncode == code, done.stdout + done.stderr
        return done.stdout + done.stderr

    def ran(self) -> list[str]:
        log = Path(self.env["STUB_SYSTEMD"]) / "ran.log"
        return log.read_text().splitlines() if log.exists() else []

    def status(self) -> dict:
        return json.loads(self.run("bigscreen-suite status --json"))

    def rows(self, key: str) -> dict[str, str]:
        return {row["component"]: row[key] for row in self.status()["components"] if row["installed"]}

    def all_active(self) -> bool:
        rows = self.rows("service")
        return len(rows) == len(COMPONENTS) and set(rows.values()) == {"active"}

    def codes(self) -> set[str]:
        found = json.loads(self.run("bigscreen-suite doctor --json", None))["findings"]
        return {finding["code"] for finding in found}

    def programs(self) -> list[int]:
        return sessions.processes(f"{self.home}/.local/share/")

    def publish(self, components: str, suite: str) -> None:
        """Release every component at one version and a suite that pins them."""
        tested = self.root / f"versions-{suite}.toml"
        tested.write_text(releases.publish_components(self.server, components, portable=True))
        publish_suite(self.server, build(suite, self.root / "dist", tested), suite)


@pytest.fixture
def tv():
    with sessions.short_folder() as root:
        server = ReleaseServer(root / "server")
        television = Television(root, server)
        television.session.login()
        try:
            yield television
        finally:
            for log in sorted((television.home / ".local/share/bigscreen-suite/state/log").glob("*.log")):
                print(f"{log.name}:\n{log.read_text()}")
            television.run("bigscreen-suite uninstall", None)
            # What it leaves to the person, and the next test may have the same HOME.
            shutil.rmtree(television.home / ".local/share/bigscreen-bridge", ignore_errors=True)
            television.session.logout()
            server.close()


def relogin(tv: Television) -> None:
    tv.session.logout()
    if command := os.environ.get("SERVICES_RELOGIN"):
        tv.run(command)
    elif BACKEND == "xdg-supervisor":
        assert sessions.until(lambda: not tv.programs()), "the services end with the session"
    if BACKEND != "systemd-user":
        assert sessions.until(lambda: set(tv.rows("service").values()) == {"waiting"}, 30, 1)
        tv.run("bigscreen-suite service status plasma-glance.service")  # 0: it is no failure
    before = len(tv.ran())
    tv.session.login()
    assert sessions.until(tv.all_active, 60, 1), "the services are back"
    if BACKEND != "systemd-user":
        display = tv.env["WAYLAND_DISPLAY"]
        assert sessions.until(
            lambda: sum(line.endswith(f"serves on {display}") for line in tv.ran()[before:]) >= 5
        ), "in the new session"


def test_the_whole_life_of_services_that_run(tv):
    note = tv.home / ".config/plasma-glance/config.json"
    pairing = tv.home / ".config/bigscreen-bridge/pairing.json"
    for path in (note, pairing):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"mine": true}')
    entries = {path.name for path in (tv.home / ".config").rglob("*")}

    # Install.
    tv.publish("1.0.0", "1.0.0")
    tv.run(tv.line)
    assert sessions.until(tv.all_active, 30, 1)
    status = tv.status()
    assert status["suite"]["service_backend"] == BACKEND
    assert set(tv.rows("updates").values()) == {"on"}
    record = json.loads((tv.home / ".local/share/bigscreen-suite/state/install.json").read_text())
    assert record["service_backend"] == BACKEND
    assert not {code for code in tv.codes() if code.startswith(("service.", "update."))}

    # Again: nothing is installed twice and nothing stops.
    before = tv.programs()
    assert "plasma-glance 1.0.0 is already installed; left as it is" in tv.run(tv.line)
    assert set(before) <= set(tv.programs())
    assert len(releases.installs(tv.env)) == 5

    relogin(tv)

    # The nightly update of one component, now.
    tv.run("bigscreen-suite update --only glance")
    who = "systemd" if BACKEND == "systemd-user" else BACKEND
    assert sessions.until(lambda: f"plasma-glance 1.0.0 updates for {who}" in tv.ran())

    # A service that is stopped, and one that keeps failing.
    if BACKEND != "systemd-user":
        tv.run("bigscreen-suite service stop plasma-ambient.service")
        assert tv.rows("service")["plasma-ambient"] == "inactive"
        assert "service.not-running" in tv.codes()
        tv.run("bigscreen-suite service start plasma-ambient.service")
        assert sessions.until(tv.all_active, 20, 0.5)

    # An upgrade, and one that is undone.
    tv.publish("1.1.0", "1.0.1")
    tv.run(tv.line)
    assert sessions.until(tv.all_active, 30, 1)
    assert set(tv.rows("installed").values()) == {"1.1.0"}
    assert "plasma-glance 1.1.0 serves on" in "\n".join(tv.ran())
    (Path(tv.env["STUB_SYSTEMD"]) / "broken").write_text("plasma-glance 1.2.0\n")
    tv.publish("1.2.0", "1.0.2")
    out = tv.run(tv.line, 1)
    assert "plasma-glance 1.2.0 does not stay up; back to 1.1.0" in out
    assert "plasma-glance: failed" in out
    assert sessions.until(tv.all_active, 30, 1)
    assert tv.rows("installed") == {**dict.fromkeys(COMPONENTS, "1.2.0"), "plasma-glance": "1.1.0"}

    # A release of the suite that does not work is not kept.
    broken = tv.root / "broken.toml"
    broken.write_text("schema = 2\n")
    publish_suite(tv.server, build("1.0.3", tv.root / "dist", broken), "1.0.3")
    tv.run("bigscreen-suite maintain", 1)
    assert tv.run("bigscreen-suite --version").strip() == "bigscreen-suite 1.0.2"
    assert tv.all_active()

    # The release that failed works after all, and the suite's automatic updates go off.
    (Path(tv.env["STUB_SYSTEMD"]) / "broken").unlink()
    tv.run("bigscreen-suite install --no-auto-update")
    assert set(tv.rows("installed").values()) == {"1.2.0"}
    assert tv.rows("updates")["plasma-glance"] == "off"
    assert tv.rows("updates")["bigscreen-remote"] == "on", "installed before: left as it was"
    assert tv.status()["suite"]["updates"] == "off"
    relogin(tv)
    assert tv.status()["suite"]["updates"] == "off"

    # Gone, but for what is the person's.
    out = tv.run("bigscreen-suite uninstall")
    if BACKEND == "systemd-user":  # the bridge has no uninstaller; its services are the person's to end
        tv.run(out.partition("to remove it: ")[2].partition(", then")[0])
        tv.run("rm -r ~/.local/share/bigscreen-bridge ~/.config/systemd/user/bigscreen-bridge*")
    assert sessions.until(lambda: not tv.programs()), "nothing runs any more"
    assert not (tv.home / ".local/share/bigscreen-suite").exists()
    assert tv.session.entries == []
    assert (note.read_text(), pairing.read_text()) == ('{"mine": true}',) * 2
    left = {path.name for path in (tv.home / ".config").rglob("*") if path.is_file()} - entries
    # The bridge's own config; systemd keeps the folders of what was enabled once.
    assert left <= {"config.json"}


def test_no_automatic_updates_from_the_start(tv):
    tv.publish("1.0.0", "1.0.0")
    tv.run(f"{tv.line} -s -- --no-auto-update --only glance,remote")
    assert sessions.until(lambda: set(tv.rows("service").values()) == {"active"}, 30, 1)
    assert set(tv.rows("updates").values()) == {"off"}
    assert tv.status()["suite"]["updates"] == "off"
    before = tv.programs()
    tv.run("bigscreen-suite service auto-update plasma-glance-update.timer on")
    assert tv.rows("updates") == {"plasma-glance": "on", "bigscreen-remote": "off"}
    assert set(before) <= set(tv.programs())

    # The same line without the option, with newer releases: nothing that was off goes on.
    tv.publish("1.1.0", "1.0.1")
    out = tv.run(f"{tv.line} -s -- --only glance,remote")
    assert "off where they were switched off before: bigscreen-remote, bigscreen-suite." in out
    assert set(tv.rows("installed").values()) == {"1.1.0"}
    assert tv.rows("updates") == {"plasma-glance": "on", "bigscreen-remote": "off"}
    assert tv.status()["suite"]["updates"] == "off"
