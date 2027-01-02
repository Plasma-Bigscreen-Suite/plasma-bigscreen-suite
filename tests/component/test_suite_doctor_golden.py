"""`doctor` on KDE neon prints what it printed before the capability probe existed.

The files in tests/fixtures/golden were recorded with the release before the probe (commit
aa1ff12) by running this file with RECORD_GOLDEN=1. Every line in them must still be printed,
unchanged and in the same order; lines may only be added, and only as `limitation:` findings. The one for
an Assist without its overlay was changed since, because what it advised did not help.
"""

import dataclasses
import difflib
import json
import os
import sys
from pathlib import Path

import pytest

from bigscreen_suite import doctor, install, state, versions
from bigscreen_suite.components import BY_KEY
from tests.component.suite_support import television
from tests.fixtures import releases
from tests.fixtures.bigscreen_ui import module
from tests.fixtures.bigscreen_ui import system as fake_system

GOLDEN = Path(__file__).resolve().parents[1] / "fixtures/golden"
SCREENS = "bigscreen-bridge,bigscreen-remote"


def installed(tmp_path, server, qt="6.12.0", missing=()):
    """Every component and the suite, on a television with fake Qt and KDE Frameworks."""
    tv = television(tmp_path, server)
    tv.ctx.versions = dataclasses.replace(tv.ctx.versions, libraries=versions.packaged().libraries)
    tv.ctx.machine = "x86_64"
    tv.ctx.system.environ["FAKE_SCREEN_IMPORTS"] = SCREENS
    libs, qml = fake_system(tv.root, qt, missing=missing)
    tv.ctx.libdirs = (str(libs),)
    tv.ctx.system.environ["STUB_QT_QML"] = str(qml)
    install.install(tv.ctx, None, True, None)
    folder = tv.ctx.paths.releases / "1.0.0"
    folder.mkdir(parents=True)
    tv.ctx.paths.current.symlink_to(folder)
    overlay = BY_KEY["assist"].data(tv.ctx.paths) / BY_KEY["assist"].overlay
    overlay.parent.mkdir(parents=True)
    overlay.touch()
    sees = {key: {"present": True} for key in ("glance", "ambient", "assist")}
    stub = Path(tv.env["STUB_SYSTEMD"])
    (stub / "bridge-status.json").write_text(json.dumps({"diagnostics": {"components": sees}}))
    tv.lines.clear()
    return tv, qml


def healthy(tmp_path, server):
    tv, qml = installed(tmp_path, server)
    module(qml)
    return tv


def no_library(tmp_path, server):
    tv, _ = installed(tmp_path, server)
    return tv


def old_system(tmp_path, server):
    tv, qml = installed(tmp_path, server, qt="6.10.2", missing=("libKF6I18n.so.6", "kirigami"))
    module(qml, qt=(6, 11))
    for key in ("glance", "ambient"):
        info = BY_KEY[key].data(tv.ctx.paths) / BY_KEY[key].build_info
        info.write_text("version=1.0.0\nqt=6.12.0\narch=x86_64\n")
    return tv


def broken(tmp_path, server):
    tv, qml = installed(tmp_path, server)
    module(qml, version="0.0.9")
    path = Path(tv.env["STUB_SYSTEMD"]) / "state.json"
    value = json.loads(path.read_text())
    for name in ("plasma-glance", "bigscreen-bridge", "bigscreen-suite"):
        value["enabled"].remove(f"{name}-update.timer")
    value["active"]["plasma-ambient.service"] = "failed"
    path.write_text(json.dumps(value))
    (tv.ctx.paths.units / "plasma-assist-update.timer").unlink()
    (BY_KEY["assist"].data(tv.ctx.paths) / BY_KEY["assist"].overlay).unlink()
    BY_KEY["bridge"].config(tv.ctx.paths).chmod(0o755)
    state.write(tv.ctx.paths.state / "update.json", {"bad": ["1.0.1"]})
    tv.ctx.system.environ["BIGSCREEN_REMOTE_GROUPS"] = "tv"
    tv.ctx.system.environ["BIGSCREEN_REMOTE_UINPUT"] = str(tv.root / "no-uinput")
    stubs = tv.root / "stubs"
    stubs.mkdir()
    for tool in releases.STUBS.iterdir():
        if tool.name != "cec-client":
            (stubs / tool.name).symlink_to(tool)
    (stubs / "python3").symlink_to(sys.executable)
    tv.ctx.system.environ["PATH"] = str(stubs)
    return tv


@pytest.mark.parametrize(
    ("scene", "code"),
    [(healthy, 0), (no_library, 0), (old_system, 1), (broken, 1)],
    ids=lambda v: getattr(v, "__name__", ""),
)
def test_every_line_of_before_is_still_there(tmp_path, release_server, scene, code):
    tv = scene(tmp_path, release_server)
    assert doctor.doctor(tv.ctx) == code
    printed = tv.text.replace(str(tmp_path), "<ROOT>").replace(str(tmp_path.resolve()), "<ROOT>") + "\n"
    path = GOLDEN / f"doctor-{scene.__name__}.txt"
    if os.environ.get("RECORD_GOLDEN"):
        path.write_text(printed)
    before = path.read_text().splitlines()
    changes = difflib.ndiff(before, printed.splitlines())
    assert [line for line in changes if line.startswith("- ")] == []
    if scene is healthy:
        assert printed == path.read_text()
