"""The released files, installed the way a person does it, into a television's private HOME.

The suite's real release files are built (`packaging/build_release.py`, as the release job does,
or taken from BIGSCREEN_SUITE_DIST when the package job built them already) and served with fake
component releases over local HTTPS. Then, with curl, sh, sha256sum and python3 as they are:

- `curl -fsSL .../releases/latest/download/get.sh | sh` installs everything;
- running it again changes nothing that is installed;
- `bigscreen-suite maintain` (what the suite's timer runs) updates the suite from 1.0.0 to 1.0.1;
- a release that fails its health check (1.0.2, and 1.0.3 for what it says about systems) is not
  kept and 1.0.1 stays in use;
- all of it once more with the probe looking at this computer instead of recorded facts;
- a tampered program is refused by get.sh before it runs;
- `uninstall` removes it all;
- `... | sh -s -- --all` adds every application: Stremio TV's checked bundle and Couchside's
  signed repository through `flatpak --user`, and VacuumTube's real released installer.

systemctl, busctl and flatpak are stubs (tests/fixtures/bin); nothing touches the real user
session or a real Flatpak installation.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests.fixtures.releases import (
    ORGANIZATION,
    ReleaseServer,
    flatpak_calls,
    flatpak_state,
    installs,
    publish_components,
    system_vacuumtube,
    television,
)

ROOT = Path(__file__).resolve().parents[2]
SUITE = "plasma-bigscreen-suite"
LINE = "curl -fsSL {url}/{org}/{repo}/releases/latest/download/get.sh | sh"


def build(version: str, out: Path, versions: Path, source: Path = ROOT) -> Path:
    folder = out / version
    subprocess.run(
        [
            sys.executable,
            str(source / "packaging/build_release.py"),
            *("--version", version, "--out", str(folder), "--versions", str(versions)),
        ],
        check=True,
        capture_output=True,
    )
    return folder


def publish_suite(server: ReleaseServer, folder: Path, version: str) -> None:
    names = (f"bigscreen-suite-{version}.pyz", "get.sh")
    server.publish(SUITE, f"v{version}", {name: (folder / name).read_bytes() for name in names})


@pytest.fixture(scope="module")
def releases(tmp_path_factory):
    root = tmp_path_factory.mktemp("integration")
    server = ReleaseServer(root / "server")
    tested = root / "versions.toml"
    tested.write_text(publish_components(server))
    broken = root / "broken.toml"
    broken.write_text("schema = 2\n")
    # A release whose requirements ask for something capabilities.toml does not name.
    source = root / "source"
    for name in ("packaging", "src/bigscreen_suite", "get.sh", "versions.toml"):
        copy = shutil.copytree if (ROOT / name).is_dir() else shutil.copyfile
        (source / name).parent.mkdir(parents=True, exist_ok=True)
        copy(ROOT / name, source / name)
    requirements = source / "src/bigscreen_suite/data/requirements.json"
    requirements.write_text(requirements.read_text().replace('"cxx-compiler"', '"no-such-thing"'))
    dist = Path(os.environ["BIGSCREEN_SUITE_DIST"]) if os.environ.get("BIGSCREEN_SUITE_DIST") else None
    folders = {
        "1.0.0": dist / "1.0.0" if dist else build("1.0.0", root / "dist", tested),
        "1.0.1": dist / "1.0.1" if dist else build("1.0.1", root / "dist", tested),
        "1.0.2": build("1.0.2", root / "dist", broken),
        "1.0.3": build("1.0.3", root / "dist", tested, source),
    }
    yield server, folders
    server.close()


def shell(command: str, env: dict[str, str], *, check: bool = True) -> subprocess.CompletedProcess:
    done = subprocess.run(["sh", "-c", command], env=env, capture_output=True, text=True, timeout=120)
    if check and done.returncode != 0:
        raise AssertionError(f"{command} failed ({done.returncode}):\n{done.stdout}\n{done.stderr}")
    return done


def stub(env: dict[str, str]) -> dict:
    return json.loads((Path(env["STUB_SYSTEMD"]) / "state.json").read_text())


def test_install_update_roll_back_and_uninstall(tmp_path, releases):
    server, folders = releases
    publish_suite(server, folders["1.0.0"], "1.0.0")
    env = television(tmp_path, server)
    env["PATH"] = f"{env['HOME']}/.local/bin:{env['PATH']}"
    line = LINE.format(url=server.url, org=ORGANIZATION, repo=SUITE)

    first = shell(line, env)
    out = first.stdout
    assert "Plasma Bigscreen Suite v1.0.0: downloading its command and SHA256SUMS" in out
    assert "Plasma Bigscreen Suite 1.0.0: installing for" in out
    assert "plasma-glance 1.0.0: its own get.sh, checked against SHA256SUMS first" in out
    assert "Next:" in out
    assert "open Remote Settings, Glance Settings, Ambient Settings, Assist Settings" in out
    assert len(installs(env)) == 5
    assert flatpak_calls(env) == [], "no application without --apps or --all"
    launcher = Path(env["HOME"]) / ".local/bin/bigscreen-suite"
    assert launcher.resolve().parent.name == "1.0.0"
    assert "bigscreen-suite-update.timer" in stub(env)["enabled"]

    again = shell(line, env)
    assert len(installs(env)) == 5
    assert "plasma-assist 1.0.0 is already installed; left as it is" in again.stdout

    status = json.loads(shell("bigscreen-suite status --json", env).stdout)
    assert status["suite"]["installed"] == "1.0.0"
    assert {row["installed"] for row in status["components"]} == {"1.0.0"}

    publish_suite(server, folders["1.0.1"], "1.0.1")
    shell("bigscreen-suite maintain", env)
    assert shell("bigscreen-suite --version", env).stdout.strip() == "bigscreen-suite 1.0.1"

    publish_suite(server, folders["1.0.2"], "1.0.2")
    failed = shell("bigscreen-suite maintain", env, check=False)
    assert failed.returncode == 1
    assert "1.0.2 failed its health check" in failed.stdout
    assert shell("bigscreen-suite --version", env).stdout.strip() == "bigscreen-suite 1.0.1"
    timers = json.loads((Path(env["XDG_DATA_HOME"]) / "bigscreen-suite/state/timers.json").read_text())
    assert {row["found"] for row in timers["timers"]} == {"on"}

    (Path(env["STUB_SYSTEMD"]) / "bridge-status.json").write_text(
        json.dumps(
            {"diagnostics": {"components": {k: {"present": True} for k in ("glance", "ambient", "assist")}}}
        )
    )
    doctor = shell("bigscreen-suite doctor", env)
    assert "warning: bigscreen-suite: release 1.0.2 failed its health check" in doctor.stdout
    assert "problem:" not in doctor.stdout

    shell("bigscreen-suite uninstall", env)
    assert not (Path(env["XDG_DATA_HOME"]) / "bigscreen-suite").exists()
    assert not launcher.is_symlink()
    assert not (Path(env["XDG_DATA_HOME"]) / "plasma-glance").exists()


def test_a_release_whose_advice_is_broken_is_not_kept(tmp_path, releases):
    server, folders = releases
    publish_suite(server, folders["1.0.0"], "1.0.0")
    env = television(tmp_path, server)
    env["PATH"] = f"{env['HOME']}/.local/bin:{env['PATH']}"
    shell(LINE.format(url=server.url, org=ORGANIZATION, repo=SUITE) + " -s -- --only glance", env)
    publish_suite(server, folders["1.0.3"], "1.0.3")
    failed = shell("bigscreen-suite maintain", env, check=False)
    assert failed.returncode == 1
    assert "1.0.3 failed its health check" in failed.stdout
    assert shell("bigscreen-suite --version", env).stdout.strip() == "bigscreen-suite 1.0.0"


def test_the_whole_life_of_an_installation_with_the_real_probe(tmp_path, releases):
    """No recorded facts: the released program looks at the computer the test runs on, whatever it
    is, and what it finds there stops nothing."""
    server, folders = releases
    publish_suite(server, folders["1.0.0"], "1.0.0")
    env = television(tmp_path, server)
    del env["BIGSCREEN_PROBE_FACTS"]
    env["PATH"] = f"{env['HOME']}/.local/bin:{env['PATH']}"
    line = LINE.format(url=server.url, org=ORGANIZATION, repo=SUITE)

    out = shell(line, env).stdout
    assert len(installs(env)) == 5
    assert "fault in the suite" not in out
    report = json.loads(shell("bigscreen-suite probe --json", env).stdout)
    assert report["context"]["root_override"] is None
    assert report["facts"]["python"]["version"]["value"] == sys.version.split()[0]
    assert not [e for e in report["context"]["errors"] if "Error: " in e]

    updated = shell("bigscreen-suite update", env).stdout
    assert "plasma-glance: its own updater is running" in updated
    publish_suite(server, folders["1.0.1"], "1.0.1")
    shell("bigscreen-suite maintain", env)
    assert shell("bigscreen-suite --version", env).stdout.strip() == "bigscreen-suite 1.0.1"

    doctor = json.loads(shell("bigscreen-suite doctor --json", env, check=False).stdout)
    assert doctor["enforced"] is False
    assert doctor["platform"]["libc.kind"] == report["facts"]["libc"]["kind"]
    assert "suite.advice-failed" not in [finding["code"] for finding in doctor["findings"]]
    assert doctor["components"]["plasma-glance"]["installed"] == "1.0.0"

    shell("bigscreen-suite uninstall", env)
    assert not (Path(env["XDG_DATA_HOME"]) / "bigscreen-suite").exists()
    assert not (Path(env["XDG_DATA_HOME"]) / "plasma-glance").exists()


def test_options_through_the_pipe(tmp_path, releases):
    server, folders = releases
    publish_suite(server, folders["1.0.0"], "1.0.0")
    env = television(tmp_path, server)
    line = LINE.format(url=server.url, org=ORGANIZATION, repo=SUITE) + " -s -- --only glance --no-auto-update"
    done = shell(line, env)
    assert installs(env) == ["plasma-glance 1.0.0 args=--no-auto-update pin=v1.0.0"]
    assert "Automatic updates: off" in done.stdout
    assert stub(env)["enabled"] == ["plasma-glance.service"]


def test_a_tampered_program_is_refused_before_it_runs(tmp_path, releases):
    server, folders = releases
    publish_suite(server, folders["1.0.0"], "1.0.0")
    server.releases[SUITE]["v1.0.0"]["bigscreen-suite-1.0.0.pyz"] += b"\n"
    env = television(tmp_path, server)
    done = shell(LINE.format(url=server.url, org=ORGANIZATION, repo=SUITE), env, check=False)
    assert done.returncode != 0
    assert "does not match SHA256SUMS; nothing was installed" in done.stderr
    assert installs(env) == []
    assert not (Path(env["XDG_DATA_HOME"]) / "bigscreen-suite").exists()


def test_get_sh_refuses_plain_http_and_bad_versions(tmp_path, releases):
    server, _ = releases
    env = television(tmp_path, server)
    get = ROOT / "get.sh"
    done = shell(f"sh {get}", {**env, "BIGSCREEN_SUITE_GITHUB": "http://127.0.0.1:9"}, check=False)
    assert done.returncode == 2
    assert "must be an https:// address" in done.stderr
    done = shell(f"sh {get}", {**env, "BIGSCREEN_SUITE_VERSION": "v1.0.0;rm"}, check=False)
    assert "Not a release: v1.0.0;rm" in done.stderr
    done = shell(f"sh {get}", {**env, "BIGSCREEN_SUITE_VERSION": "v9.9.9"}, check=False)
    assert "Cannot download SHA256SUMS of the suite v9.9.9; nothing was installed." in done.stderr


def test_everything_with_all_through_the_pipe(tmp_path, releases):
    server, folders = releases
    publish_suite(server, folders["1.0.0"], "1.0.0")
    env = television(tmp_path, server)
    env["PATH"] = f"{env['HOME']}/.local/bin:{env['PATH']}"
    system_vacuumtube(env, "2.1.1")
    done = shell(LINE.format(url=server.url, org=ORGANIZATION, repo=SUITE) + " -s -- --all", env)
    out = done.stdout
    assert len(installs(env)) == 5
    for line in (
        "stremio-tv: installed",
        "couchside: installed",
        "vacuumtube: installed",
        "flimmer: not available",
    ):
        assert line in out.splitlines()
    installed = flatpak_state(env)["user"]
    assert installed["io.github.shreyasajj.StremioTV"]["version"] == "1.0.0"
    assert installed["io.github.shreyasajj.Couchside"]["origin"] == "couchside"
    assert all(remote["gpg"] for remote in flatpak_state(env)["remotes"].values())
    assert (Path(env["HOME"]) / ".local/bin/vacuumtube-bridge-update").exists()
    assert "vacuumtube-bridge-update.timer" in stub(env)["enabled"]

    status = json.loads(shell("bigscreen-suite status --json", env).stdout)
    rows = {row["app"]: row for row in status["apps"]}
    assert rows["stremio-tv"]["installed"] == "1.0.0"
    assert rows["vacuumtube"]["flathub"] == "2.1.1"
    assert rows["flimmer"]["installed"] is None

    shell("bigscreen-suite uninstall", env)
    assert flatpak_state(env)["user"] == {}
    assert "rocks.shy.VacuumTube" in flatpak_state(env)["system"], "root's VacuumTube stays"
    assert not (Path(env["HOME"]) / ".local/bin/vacuumtube-bridge-update").exists()


def test_applications_chosen_through_the_environment(tmp_path, releases):
    server, folders = releases
    publish_suite(server, folders["1.0.0"], "1.0.0")
    env = {
        **television(tmp_path, server),
        "BIGSCREEN_SUITE_ONLY": "glance",
        "BIGSCREEN_SUITE_APPS": "couchside",
    }
    done = shell(LINE.format(url=server.url, org=ORGANIZATION, repo=SUITE), env)
    assert installs(env) == ["plasma-glance 1.0.0 args= pin=v1.0.0"]
    assert "couchside: installed" in done.stdout.splitlines()
    assert list(flatpak_state(env)["user"]) == ["io.github.shreyasajj.Couchside"]


def test_the_probe_is_released_as_one_file(tmp_path, releases):
    _, folders = releases
    probe = folders["1.0.0"] / "bigscreen_probe.py"
    sums = (folders["1.0.0"] / "SHA256SUMS").read_text()
    assert f"{hashlib.sha256(probe.read_bytes()).hexdigest()}  bigscreen_probe.py\n" in sums
    env = {"HOME": str(tmp_path), "PATH": os.environ["PATH"]}
    done = subprocess.run(
        [sys.executable, "-I", str(probe), "--json", "--only", "cpu"],
        env=env,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    assert list(json.loads(done.stdout)["facts"]) == ["cpu"]


def test_get_sh_with_a_sha256sum_that_knows_no_options(tmp_path, releases):
    server, folders = releases
    publish_suite(server, folders["1.0.0"], "1.0.0")
    env = television(tmp_path, server)
    tools = tmp_path / "tools"
    tools.mkdir()
    (tools / "sha256sum").write_text(
        '#!/bin/sh\n[ $# = 0 ] || { echo "sha256sum: unrecognized option: $1" >&2; exit 1; }\n'
        f'exec "{sys.executable}" -c "import hashlib, sys\n'
        "print(hashlib.sha256(sys.stdin.buffer.read()).hexdigest() + '  -')\"\n"
    )
    (tools / "sha256sum").chmod(0o755)
    env["PATH"] = f"{tools}:{env['PATH']}"
    line = LINE.format(url=server.url, org=ORGANIZATION, repo=SUITE)
    shell(f"{line} -s -- --only glance", env)
    assert [run.split()[0] for run in installs(env)] == ["plasma-glance"]
