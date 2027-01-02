"""The owner's television, KDE neon with systemd, sees no change from the service backends.

Whole lives of an installation, command by command: what each prints, its exit status, every call
of systemctl, and every file under HOME with its contents and mode. tests/fixtures/golden/
neon-*.json were recorded by running this file with RECORD_GOLDEN=1 on main before the service
backends existed (commit ceafbda). The records may gain keys (ADDED), and systemctl may be asked about
more units (ASKED), which changes nothing; nothing else may differ. One line was changed since, in the
records too: what `doctor` advises for an Assist without its overlay, which did not help.
"""

import json
import os
import re
from pathlib import Path

import pytest

from bigscreen_suite import cli, fetch, versions
from bigscreen_suite.context import Context
from bigscreen_suite.paths import Paths
from bigscreen_suite.system import System
from tests.fixtures import platforms, programs, releases

GOLDEN = Path(__file__).resolve().parents[1] / "fixtures/golden"
TIME = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
ADDED = {
    "install.json": {"verdicts", "probe", "service_backend", "programs", "auto_update_failed", "unfinished"}
}
ASKED = "--user show --property=LoadState,ActiveState,UnitFileState "
LIVES = {
    "neon-default": [
        ["install"],
        ["install"],
        ["status"],
        ["update"],
        ["maintain"],
        ["status"],
        ["doctor"],
        ["uninstall", "--only", "glance"],
        ["uninstall"],
    ],
    "neon-no-auto-update": [
        ["install", "--no-auto-update", "--all"],
        ["status"],
        ["maintain"],
        ["doctor"],
        ["update", "--only", "ambient,vacuumtube"],
        ["uninstall"],
    ],
}


def files(home: Path) -> dict:
    found = {}
    for path in sorted(home.rglob("*")):
        name = str(path.relative_to(home))
        if path.is_symlink():
            found[name] = f"-> {os.readlink(path)}"
        elif path.is_dir():
            found[name] = f"folder {path.stat().st_mode & 0o777:o}"
        else:
            found[name] = [f"{path.stat().st_mode & 0o777:o}", path.read_text()]
    return found


def without_new_questions(now: list[str], before: list[str]) -> list[str]:
    """The calls of `now` without the questions about a unit that `before` does not have there."""
    kept, left = [], list(before)
    for call in now:
        if left and call == left[0]:
            left.pop(0)
        elif call.startswith(ASKED):
            continue
        kept.append(call)
    return kept


def live(tmp_path, server, commands) -> list[dict]:
    text = releases.publish_components(server, recorded=True)
    programs.publish(server)
    # Recorded without a release of the suite; other tests publish some on the server they share.
    server.latest.pop("plasma-bigscreen-suite", None)
    releases.system_vacuumtube(env := releases.television(tmp_path, server))
    neon = tmp_path / "neon"
    neon.mkdir()
    platforms.neon(neon)
    env["BIGSCREEN_PROBE_ROOT"] = str(neon)
    told = []

    def said(value: str) -> str:
        for real in (str(tmp_path.resolve()), str(tmp_path)):
            value = value.replace(real, "<ROOT>")
        return TIME.sub("<TIME>", value.replace(server.url, "<SERVER>"))

    for argv in commands:
        lines: list[str] = []
        before = len(releases.calls(env))
        code = cli.run(
            argv,
            env,
            lambda environ, lines=lines: Context(
                paths=Paths.from_environment(environ),
                versions=versions.load(text),
                system=System(environ),
                fetcher=fetch.Fetcher(server.client_context(), timeout=10),
                github=server.url,
                out=lines.append,
                machine="x86_64",
            ),
        )
        step = {
            "command": argv,
            "code": code,
            "printed": lines,
            "systemctl": releases.calls(env)[before:],
            "files": files(Path(env["HOME"])),
        }
        told.append(json.loads(said(json.dumps(step))))
    return told


@pytest.mark.parametrize("name", LIVES)
def test_every_command_does_what_it_did(tmp_path, release_server, name, monkeypatch):
    monkeypatch.setattr("getpass.getuser", lambda: "tv")
    monkeypatch.setattr("bigscreen_suite.selfupdate.__version__", "1.0.0")
    monkeypatch.setattr("bigscreen_suite.install.__version__", "1.0.0")
    monkeypatch.setattr("bigscreen_suite.status.__version__", "1.0.0")
    os.umask(0o022)
    now = live(tmp_path, release_server, LIVES[name])
    path = GOLDEN / f"{name}.json"
    if os.environ.get("RECORD_GOLDEN"):
        path.write_text(json.dumps(now, indent=1) + "\n")
    for step, before in zip(now, json.loads(path.read_text()), strict=True):
        for where, about in step["files"].items():
            added = ADDED.get(where.rsplit("/", 1)[-1])
            if added and where in before["files"]:
                record = {k: v for k, v in json.loads(about[1]).items() if k not in added}
                about[1] = json.dumps(record, indent=2, sort_keys=True) + "\n"
        step["systemctl"] = without_new_questions(step["systemctl"], before["systemctl"])
        assert step == before, step["command"]
