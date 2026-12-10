"""KDE Bigscreen UI end to end: the released command, installed with the piped get.sh into a
television's private HOME, then run as `bigscreen-suite doctor` and `uninstall`.

The release is built from this tree (`packaging/build_release.py`) with a tested set that carries
the suite's library pin, and served with fake component releases over local HTTPS. Whose screen
imports the module is chosen with FAKE_SCREEN_IMPORTS (tests/fixtures/releases.py); the
television's Qt, KDE Frameworks and module are fake folders (tests/fixtures/bigscreen_ui.py),
reached through the stub qtpaths6 and BIGSCREEN_SUITE_LIBDIRS. Nothing reads the real system.

What the component tests cannot show: the released program reads the pin, finds (or does not
find) the module through the environment it is started with, prints the warning, and keeps every
exit status and every other line exactly as on a television whose screens do not import it.
"""

from __future__ import annotations

import platform
import subprocess
import sys
from pathlib import Path

import pytest

from tests.fixtures.bigscreen_ui import LIBRARY, PIN, module, system
from tests.fixtures.releases import ORGANIZATION, ReleaseServer, installs, publish_components, television

ROOT = Path(__file__).resolve().parents[2]
SUITE = "plasma-bigscreen-suite"
LINE = "curl -fsSL {url}/{org}/{repo}/releases/latest/download/get.sh | sh"
BOTH = "bigscreen-bridge,bigscreen-remote"
TRIPLET = {"x86_64": "x86_64-linux-gnu", "aarch64": "aarch64-linux-gnu"}.get(platform.machine(), "")


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    root = tmp_path_factory.mktemp("bigscreen-ui")
    server = ReleaseServer(root / "server")
    tested = root / "versions.toml"
    tested.write_text(publish_components(server) + LIBRARY)
    folder = root / "dist"
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "packaging/build_release.py"),
            *("--version", "1.0.0", "--out", str(folder), "--versions", str(tested)),
        ],
        check=True,
        capture_output=True,
    )
    names = ("bigscreen-suite-1.0.0.pyz", "get.sh")
    server.publish(SUITE, "v1.0.0", {name: (folder / name).read_bytes() for name in names})
    yield server
    server.close()


def tv(root: Path, server: ReleaseServer, screens: str) -> dict:
    """A television's environment; `screens`: whose releases' screens import the module. Its
    libraries and Qt's QML directory are fake, with no module in them."""
    env = television(root, server)
    env["PATH"] = f"{env['HOME']}/.local/bin:{env['PATH']}"
    env["FAKE_SCREEN_IMPORTS"] = screens
    libs, qml = system(root / "system")
    env["BIGSCREEN_SUITE_LIBDIRS"] = str(libs)
    env["STUB_QT_QML"] = str(qml)
    return env


def prefix_qml(env: dict) -> Path:
    return Path(env["XDG_DATA_HOME"]) / f"bigscreen-suite/bigscreen-ui/lib/{TRIPLET}/qml"


def run(command: str, env: dict) -> tuple[int, str]:
    """Exit status and output, with the television's own folder written as <ROOT>."""
    done = subprocess.run(["sh", "-c", command], env=env, capture_output=True, text=True, timeout=120)
    return done.returncode, (done.stdout + done.stderr).replace(str(Path(env["HOME"]).parent), "<ROOT>")


def without_library(found: str) -> str:
    """The output with the `bigscreen-ui` warnings (each with its indented commands) taken out."""
    lines, skipping = [], False
    for line in found.splitlines(keepends=True):
        if line.startswith("warning: bigscreen-ui: "):
            skipping = True
            continue
        if skipping and line.startswith("    "):
            continue
        skipping = False
        lines.append(line)
    return "".join(lines)


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ("missing", "Bridge Status and Remote Settings will not open: KDE Bigscreen UI (org.kde.bigscreen"),
        ("other-qt", "(the private prefix) was built for Qt 6.11 but this television has Qt 6.12.0"),
    ],
)
def test_the_released_command_warns_and_changes_nothing_else(tmp_path, server, case, expected):
    line = LINE.format(url=server.url, org=ORGANIZATION, repo=SUITE)
    plain = tv(tmp_path / "plain", server, screens="")
    adopted = tv(tmp_path / "adopted", server, screens=BOTH)
    if case == "other-qt":
        module(prefix_qml(adopted), qt=(6, 11))
    results = {}
    for name, env in (("plain", plain), ("adopted", adopted)):
        results[name] = [run(line, env), run("bigscreen-suite doctor", env)]
    (install_code, installed), (doctor_code, doctor) = results["adopted"]
    for output in (installed, doctor):
        assert "\nwarning: bigscreen-ui: Bridge Status and Remote Settings " in output
        assert expected in output
        assert "The services are not affected." in output
        assert f"git -C bigscreen-ui checkout {PIN}" in output
        assert "problem: bigscreen-ui" not in output
    assert len(installs(adopted)) == 5, "every component was installed"
    # The same exit statuses, and every other line the same, as where no screen imports it.
    assert [install_code, doctor_code] == [code for code, _ in results["plain"]]
    assert [without_library(installed), without_library(doctor)] == [out for _, out in results["plain"]]
    assert "bigscreen-ui" not in "".join(out for _, out in results["plain"])


def test_uninstall_keeps_the_private_prefix_and_removes_the_rest(tmp_path, server):
    env = tv(tmp_path, server, screens=BOTH)
    folder = module(prefix_qml(env), info=f"commit={PIN}\nqt=6.12.0\n")
    line = LINE.format(url=server.url, org=ORGANIZATION, repo=SUITE)
    assert run(line, env)[0] == 0
    code, removed = run("bigscreen-suite uninstall", env)
    assert code == 0
    prefix = "<ROOT>/home/.local/share/bigscreen-suite/bigscreen-ui"
    assert (
        "bigscreen-suite: removed (<ROOT>/home/.local/share/bigscreen-suite, bigscreen-suite-update.timer); "
        f"kept your build of KDE Bigscreen UI\n  in {prefix}; remove it yourself if no screen needs it: "
        f"rm -rf {prefix}\n"
    ) in removed
    assert (folder / "qmldir").exists() and (folder / "BUILD-INFO").exists()
    suite = Path(env["XDG_DATA_HOME"]) / "bigscreen-suite"
    assert sorted(p.name for p in suite.iterdir()) == ["bigscreen-ui"]
    home = Path(env["HOME"])
    assert not (home / ".local/bin/bigscreen-suite").is_symlink()
    assert not (home / ".config/systemd/user/bigscreen-suite-update.timer").exists()
    for repo in ("bigscreen-remote", "plasma-glance", "plasma-ambient", "plasma-assist"):
        assert not (Path(env["XDG_DATA_HOME"]) / repo).exists()
