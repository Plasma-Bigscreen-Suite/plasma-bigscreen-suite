"""tests/platforms/install.sh with a package manager that does what a test tells it."""

import shutil
import subprocess
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "platforms/install.sh"
SLOW = (
    ">>> Curl error (28): Timeout was reached for http://slow.example/fedora/a.rpm "
    "[Operation too slow. Less than 204800 bytes/sec transferred the last 10 seconds]"
)
# All the script runs; the system the tests run on has a package manager of its own.
TOOLS = (
    *("sh", "cat", "date", "grep", "mkdir", "mktemp", "rm", "sed"),
    *("sleep", "sort", "tee", "timeout", "touch", "uniq"),
)
PROGRAMS = {"apt": "apt-get", "xbps": "xbps-install"}
DOWNLOADS = {
    "dnf": "*--downloadonly*",
    "apk": "*'cache download'*",
    "apt": "*--download-only*",
    "pacman": "-Syuw*",
    "zypper": "*--download-only*",
    "xbps": "-SDy*",
}
OTHERS = [manager for manager in DOWNLOADS if manager != "dnf"]
# What the images have, and the same with the second mirror first.
IMAGES = {
    "alpine": (
        "apk",
        "etc/apk/repositories",
        "https://cdn.alpinelinux.org/v3.25/main\nhttps://cdn.alpinelinux.org/v3.25/community\n",
        "https://mirrors.edge.kernel.org/alpine/v3.25/main\n"
        "https://mirrors.edge.kernel.org/alpine/v3.25/community\n",
    ),
    "opensuse": (
        "zypper",
        "etc/zypp/repos.d/a.repo",
        "[a]\nbaseurl=http://download.opensuse.org/tumbleweed/repo/oss/\n"
        "[b]\nbaseurl=http://codecs.opensuse.org/openh264/openSUSE_Tumbleweed\n",
        "[a]\nbaseurl=http://cdn.opensuse.org/tumbleweed/repo/oss/\n"
        "[b]\nbaseurl=http://codecs.opensuse.org/openh264/openSUSE_Tumbleweed\n",
    ),
    "arch": (
        "pacman",
        "etc/pacman.d/mirrorlist",
        "",
        "Server = https://geo.mirror.pkgbuild.com/$repo/os/$arch\n"
        "Server = https://mirrors.edge.kernel.org/archlinux/$repo/os/$arch\n"
        "Server = https://fastly.mirror.pkgbuild.com/$repo/os/$arch\n",
    ),
    "void": (
        "xbps",
        "etc/xbps.d/00-repository-main.conf",
        "",
        "repository=https://repo-fastly.voidlinux.org/current\n",
    ),
    "ubuntu": (
        "apt",
        "etc/apt/sources.list.d/ubuntu.sources",
        "URIs: http://archive.ubuntu.com/ubuntu/\nURIs: http://security.ubuntu.com/ubuntu/\n",
        "URIs: mirror+file:/etc/apt/ci-mirrors.txt\n" * 2,
    ),
    "ubuntu-ports": (
        "apt",
        "etc/apt/sources.list.d/ubuntu.sources",
        "URIs: http://ports.ubuntu.com/ubuntu-ports/\n",
        "URIs: mirror+file:/etc/apt/ci-mirrors.txt\n",
    ),
    "debian": (
        "apt",
        "etc/apt/sources.list.d/debian.sources",
        "URIs: http://deb.debian.org/debian\n",
        "URIs: mirror+file:/etc/apt/ci-mirrors.txt\n",
    ),
}
# It names no other mirror.
CHIMERA = {"chimera": ("apk", "lib/apk/repositories.d/01-repo-main.list", "", "")}
IMAGE_OF = {"apk": "alpine", "zypper": "opensuse", "pacman": "arch", "xbps": "void", "apt": "ubuntu"}


@pytest.fixture
def run(tmp_path):
    def run(download="true", install="true", manager="dnf", image="", **limits):
        programs = tmp_path / "bin"
        programs.mkdir()
        for tool in TOOLS:
            (programs / tool).symlink_to(shutil.which(tool))
        program = programs / PROGRAMS.get(manager, manager)
        program.write_text(
            f'#!/bin/sh\necho "$*" >>{tmp_path}/calls\n'
            f'case "$*" in\n*clean*|update*) ;;\n{DOWNLOADS[manager]}) {download} ;;\n*) {install} ;;\nesac\n'
        )
        program.chmod(0o755)
        if manager != "dnf":
            _, path, text, _ = {**IMAGES, **CHIMERA}[image or IMAGE_OF[manager]]
            (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / path).write_text(text)
        env = {
            "PATH": str(programs),
            "CI_INSTALL_ROOT": str(tmp_path),
            "CI_PAUSE_SECONDS": "0",
            **{f"CI_{name}_SECONDS": str(seconds) for name, seconds in limits.items()},
        }
        calls = tmp_path / "calls"
        done = subprocess.run(
            [programs / "sh", SCRIPT, "a", "b"], env=env, capture_output=True, text=True, timeout=60
        )
        return done, calls.read_text().splitlines() if calls.exists() else []

    return run


def settings(tmp_path):
    return tmp_path / "etc/dnf/libdnf5.conf.d/90-ci-mirrors.conf"


def test_it_downloads_and_then_installs_with_the_settings(run, tmp_path):
    done, calls = run()
    assert done.returncode == 0, done.stderr
    install = "install -y --setopt=install_weak_deps=False"
    assert calls == [f"{install} --downloadonly a b", f"{install} a b"]
    assert "minrate=200k\n" in settings(tmp_path).read_text()


def test_it_takes_slow_mirrors_when_there_is_no_faster_one(run, tmp_path):
    """Two attempts with the settings fail, the third is without `minrate` and `timeout`."""
    done, calls = run(f"if grep -q minrate {settings(tmp_path)}; then echo '{SLOW}'; exit 1; fi")
    assert done.returncode == 0, done.stderr
    assert [call.split()[0] for call in calls] == ["install", "clean"] * 2 + ["install", "install"]
    assert settings(tmp_path).read_text() == "[main]\nmax_parallel_downloads=10\n"
    assert "no mirror is fast enough" in done.stdout


def test_it_keeps_what_the_bootstrap_settled_on(run, tmp_path):
    settings(tmp_path).parent.mkdir(parents=True)
    settings(tmp_path).write_text("[main]\n")
    done, _ = run()
    assert done.returncode == 0, done.stderr
    assert settings(tmp_path).read_text() == "[main]\n"


def test_it_fails_in_time_and_names_the_mirrors(run):
    start = time.monotonic()
    done, calls = run(f"echo '{SLOW}'; exec sleep 50", DOWNLOAD=2)
    assert done.returncode == 1
    assert time.monotonic() - start < 20
    assert "stopped after" in done.stderr and "could not be downloaded in" in done.stderr
    assert done.stderr.rstrip().endswith("slow.example")
    assert len(calls) == 1


@pytest.mark.parametrize("left, calls", [(-5, 0), (2, 1)])
def test_the_end_the_bootstrap_has_set_counts(run, tmp_path, left, calls):
    (tmp_path / "run").mkdir()
    (tmp_path / "run/install-deadline").write_text(f"{int(time.time()) + left}\n")
    done, called = run("exec sleep 50")
    assert done.returncode == 1
    assert "could not be downloaded in" in done.stderr
    assert len(called) == calls


def test_a_missing_package_still_fails_after_four_attempts(run):
    done, calls = run("exit 1")
    assert done.returncode == 1
    assert "dnf failed with status 1" in done.stderr
    assert sum("--downloadonly" in call for call in calls) == 4
    assert calls.count("clean metadata") == 3


@pytest.mark.parametrize(
    "manager, install", [("dnf", "exec sleep 50"), *((manager, "exit 3") for manager in DOWNLOADS)]
)
def test_a_failed_installation_fails(run, install, manager):
    done, _ = run(install=install, manager=manager, INSTALL=1)
    assert done.returncode == 1
    assert "downloaded but could not be installed" in done.stderr


@pytest.mark.parametrize(
    "manager, expected",
    [
        (
            "apk",
            [
                "--cache-dir /var/cache/apk --cache-packages --cache-max-age 0 "
                "cache download --add-dependencies a b",
                "--cache-dir /var/cache/apk --cache-packages add a b",
            ],
        ),
        ("pacman", ["-Syuw --noconfirm --needed a b", "-Su --noconfirm --needed a b"]),
        (
            "zypper",
            [
                "--non-interactive install --no-recommends --download-only -- a b",
                "--non-interactive --no-refresh install --no-recommends -- a b",
            ],
        ),
        ("xbps", ["-SDy a b", "-y a b"]),
        (
            "apt",
            [
                "update -qq --error-on=any",
                "install -y --no-install-recommends --download-only -o Dir::Cache::archives=CACHE a b",
                "install -y --no-install-recommends -o Dir::Cache::archives=CACHE a b",
            ],
        ),
    ],
)
def test_the_others_download_and_then_install_too(run, tmp_path, manager, expected):
    done, calls = run(manager=manager)
    assert done.returncode == 0, done.stderr
    assert calls == [call.replace("CACHE", f"{tmp_path}/var/cache/ci-archives") for call in expected]


@pytest.mark.parametrize("image", IMAGES)
def test_a_slow_mirror_is_stopped_and_the_next_one_used(run, tmp_path, image):
    """The first attempt hangs; for zypper, which leaves a slow mirror itself, it fails."""
    manager, path, _, second = IMAGES[image]
    first = "exit 1" if manager == "zypper" else "exec sleep 50"
    start = time.monotonic()
    done, _ = run(
        f"if [ ! -e {tmp_path}/again ]; then : >{tmp_path}/again; {first}; fi",
        manager=manager,
        image=image,
        ATTEMPT=1,
    )
    assert done.returncode == 0, done.stderr
    assert time.monotonic() - start < 20
    assert (tmp_path / path).read_text() == second
    reason = "zypper failed with status 1" if manager == "zypper" else "stopped after 1 seconds"
    abandoned = {
        "alpine": "https://cdn.alpinelinux.org",
        "opensuse": "http://download.opensuse.org",
        "arch": "https://fastly.mirror.pkgbuild.com",
        "void": "https://repo-default.voidlinux.org",
        "ubuntu": "http://archive.ubuntu.com/ubuntu",
        "ubuntu-ports": "http://ports.ubuntu.com/ubuntu-ports",
        "debian": "http://deb.debian.org/debian",
    }[image]
    assert done.stdout.splitlines()[-1] == f"{abandoned}  {reason}"
    if manager == "apt":
        lines = (tmp_path / "etc/apt/ci-mirrors.txt").read_text().splitlines()
        assert [line.split("\t")[1] for line in lines] == ["priority:1", "priority:2", "priority:3"]
        assert lines[2].startswith(f"{abandoned}\t")


def test_chimera_has_only_one_mirror_and_is_asked_again(run, tmp_path):
    done, calls = run("exit 1", manager="apk", image="chimera")
    assert done.returncode == 1
    assert len(calls) == 4
    written = (tmp_path / "etc/apk/repositories.d/00-ci-mirror.list").read_text()
    assert written == "set CHIMERA_REPO_URL=https://repo.chimera-linux.org\n"
    assert done.stderr.count("https://repo.chimera-linux.org  apk failed with status 1\n") == 4


@pytest.mark.parametrize("manager", ["apk", "zypper"])
def test_the_others_take_a_slow_mirror_when_there_is_no_faster_one(run, tmp_path, manager):
    """The third attempt may last longer than the first two, with the package manager's own settings."""
    count = f"{tmp_path}/count"
    done, _ = run(f"echo >>{count}; grep -c '' {count} >{count}.n; exec sleep 3", manager=manager, ATTEMPT=1)
    assert done.returncode == 0, done.stderr
    attempts = (tmp_path / "count.n").read_text().strip()
    assert attempts == ("1" if manager == "zypper" else "3")
    if manager != "zypper":
        assert "no mirror is fast enough" in done.stdout


@pytest.mark.parametrize("manager", ["apk", "pacman"])
def test_after_a_bootstrap_that_found_no_fast_mirror_the_first_attempt_is_not_cut_short(
    run, tmp_path, manager
):
    settled = {"apk": "etc/apk/config", "pacman": "run/ci-mirrors-settled"}[manager]
    (tmp_path / settled).parent.mkdir(parents=True)
    (tmp_path / settled).write_text("")
    (tmp_path / "etc").mkdir(exist_ok=True)
    (tmp_path / "etc/ci-mirrors").write_text("http://only.example\n")
    done, calls = run("exec sleep 3", manager=manager, ATTEMPT=1)
    assert done.returncode == 0, done.stderr
    assert len(calls) == 2


@pytest.mark.parametrize("manager", OTHERS)
def test_without_a_working_mirror_it_fails_and_names_each(run, manager):
    done, _ = run("exit 1", manager=manager)
    assert done.returncode == 1
    assert "could not be downloaded in 4 attempts" in done.stderr
    named = done.stderr.split("by mirror:\n")[1].splitlines()
    assert len(named) == 4 and len({line.split()[0] for line in named}) == 3
    assert all(line.endswith(" failed with status 1") for line in named)


def test_the_others_end_in_time_too(run):
    start = time.monotonic()
    done, _ = run("exec sleep 50", manager="apk", DOWNLOAD=4, ATTEMPT=1)
    assert done.returncode == 1
    assert time.monotonic() - start < 20
    assert "could not be downloaded in" in done.stderr


def test_an_index_that_does_not_arrive_fails_the_attempt(run, tmp_path):
    """apt-get update alone would only warn and go on with what it had."""
    done, _ = run(manager="apt")
    assert done.returncode == 0
    program = tmp_path / "bin/apt-get"
    program.write_text(f'#!/bin/sh\necho "$*" >>{tmp_path}/calls\nexit 100\n')
    (tmp_path / "calls").unlink()
    env = {"PATH": str(tmp_path / "bin"), "CI_INSTALL_ROOT": str(tmp_path), "CI_PAUSE_SECONDS": "0"}
    done = subprocess.run(
        [tmp_path / "bin/sh", SCRIPT, "a"], env=env, capture_output=True, text=True, timeout=60
    )
    assert done.returncode == 1
    assert set((tmp_path / "calls").read_text().splitlines()) == {"update -qq --error-on=any"}
