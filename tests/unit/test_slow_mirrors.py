"""Every installation in the CI leaves a slow mirror and has a time limit: tests/platforms/install.sh."""

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = "tests/platforms/install.sh"
BOOTSTRAPS = {".github/workflows/cross.yml", ".github/workflows/platform-legs.yml"}
SETTINGS = re.compile(r"printf '(\[main\]\\n[^']*)' >([^\s;]+)")
# A package manager that is told to fetch something, whatever options come first.
INSTALLING = re.compile(
    r"\b(?:(?:dnf5?|microdnf|yum|apt|apt-get|aptitude|zypper|apk)\s(?:[^|;&]*\s)?"
    r"(?:install|in|add|update|upgrade|dup|dist-upgrade|refresh|ref|download|fetch)\b"
    r"|pacman\s[^|;&]*-S|xbps-install\s)"
)


def files():
    found = [*(ROOT / ".github/workflows").glob("*.yml"), *(ROOT / "tests").rglob("*.sh"), ROOT / "get.sh"]
    return {path.relative_to(ROOT).as_posix(): path.read_text() for path in found}


def code(text):
    """The lines without comments and questions for a program, a continued one as one."""
    text = re.sub(r"\\\n\s*|command -v \S+", "", text)
    return [line for line in text.splitlines() if not line.lstrip().startswith("#")]


def written_by(function, manager):
    """The text the script's `strict` or `patient` prints for a package manager."""
    body = re.search(rf"^{function}\(\) \{{\n(.*?)^\}}", (ROOT / SCRIPT).read_text(), re.M | re.S)[1]
    branch = re.search(rf"^        {manager}\)(.*?);;$", body, re.M | re.S)
    return "".join(re.findall(r"'([^']*)'", branch[1])) if branch else ""


def test_the_settings_leave_a_slow_mirror_and_then_take_one():
    """Options of dnf5.conf(5); minrate for `timeout` seconds ends a download, 1000 bytes is dnf's own."""
    assert written_by("strict", "dnf") == r"[main]\nminrate=200k\ntimeout=10\nmax_parallel_downloads=10\n"
    assert written_by("patient", "dnf") == r"[main]\nmax_parallel_downloads=10\n"


@pytest.mark.parametrize(
    "manager, settings",
    [
        # zypp.conf(5): bytes a second, and for how many seconds.
        (
            "zypper",
            r"[main]\ndownload.min_download_speed = 204800\ndownload.min_download_speed_time = 10\n"
            r"download.connect_timeout = 10\n",
        ),
        # apt-transport-http(1) and apt.conf(5). Dl-Limit there is a maximum.
        ("apt", r'Acquire::http::Timeout "10";\nAcquire::https::Timeout "10";\n'),
        ("apk", "timeout 10"),  # apk(8)
    ],
)
def test_the_others_leave_a_silent_mirror_and_then_wait_as_they_always_did(manager, settings):
    assert written_by("strict", manager) == settings
    assert written_by("patient", manager) in (
        "",
        r"[main]\n",
        r'Acquire::Retries "0";\n#clear DPkg::Pre-Install-Pkgs;\n',
    )


def test_the_bootstraps_write_the_same_settings_for_dnf():
    settings = [written_by(function, "dnf") for function in ("strict", "patient")]
    for name in BOOTSTRAPS:
        written = SETTINGS.findall(files()[name])
        assert written == [(text, "/etc/dnf/libdnf5.conf.d/90-ci-mirrors.conf") for text in settings], name


@pytest.mark.parametrize(
    "name, job, tests", [("platform-legs.yml", 30 * 60, 0), ("cross.yml", 60 * 60, 10 * 60)]
)
def test_the_limits_end_before_the_job_does(name, job, tests):
    """Otherwise the job is cancelled without the message. 30 minutes is the shared workflow's default."""
    text = files()[f".github/workflows/{name}"]
    limit = re.search(r"^ +timeout-minutes: (\d+)$", text, re.M)
    assert int(limit[1]) * 60 == job if limit else job == 30 * 60
    (downloads,) = re.findall(r"date \+%s\) \+ (\d+)\)\)\" >/run/install-deadline", text)
    assert int(downloads) + seconds("INSTALL") + tests <= job - 120
    if name == "platform-legs.yml":
        assert int(downloads) == seconds("DOWNLOAD")


@pytest.mark.parametrize("name, installations, tests", [("ci.yml", 1, 60), ("neon-live.yml", 2, 15 * 60)])
def test_the_limits_of_the_other_jobs_end_before_them_too(name, installations, tests):
    job = files()[f".github/workflows/{name}"].split(f"sh {SCRIPT} ")[0]
    limit = int(re.findall(r"^    timeout-minutes: (\d+)$", job, re.M)[-1]) * 60
    downloads = int(re.findall(r"^ +CI_DOWNLOAD_SECONDS: (\d+)$", job, re.M)[-1])
    assert downloads + installations * seconds("INSTALL") + tests <= limit


def seconds(name):
    return int(re.search(rf"CI_{name}_SECONDS:-(\d+)", (ROOT / SCRIPT).read_text())[1])


def test_the_first_attempts_leave_most_of_the_time_to_the_last():
    assert 2 * seconds("ATTEMPT") <= seconds("DOWNLOAD") / 5


def test_every_installation_has_the_settings_and_a_time_limit():
    installing = {
        name: [line for line in code(text) if INSTALLING.search(line)] for name, text in files().items()
    }
    assert {name for name, lines in installing.items() if lines} == {SCRIPT, *BOOTSTRAPS}
    for name in BOOTSTRAPS:
        (line,) = installing[name]
        assert re.search(r"\btimeout -k 10 \S+ dnf ", line), name
    # In the script, `limited` runs them, or `install` hands them to it.
    for line in installing[SCRIPT]:
        assert re.search(r'\blimited "\$limit" |\) set -- ', line), line


@pytest.mark.parametrize(
    "line",
    [
        "apk add --no-cache git",
        "apt-get update -qq && true",
        "sudo apt-get install -y git",
        "pacman -Syu --noconfirm git",
        "zypper --non-interactive install git",
        "xbps-install -Syu",
        "dnf -y install git",
    ],
)
def test_an_installation_is_recognized(line):
    assert INSTALLING.search(line)


def test_the_containers_install_through_the_script():
    calls = {
        "platforms/setup.sh": 1,
        "platforms/services.sh": 5,
        "cross/support/setup-fedora.sh": 1,
        "cross/support/setup-neon.sh": 1,
    }
    for name, count in calls.items():
        lines = [line.strip() for line in code(files()[f"tests/{name}"]) if "install.sh" in line]
        assert len(lines) == count, name
        assert all(re.match(r"(CI_\w+=\d+ )*sh \S*", line) for line in lines), name


def test_the_bootstrap_of_the_other_systems_is_the_script_itself():
    """It runs before the checkout, so the job that plans the legs hands over its text."""
    legs = files()[".github/workflows/platform-legs.yml"]
    assert re.search(r"^        fi\n        \$\{\{ inputs\.installer \}\}$", legs, re.M)
    for name, job in (("ci.yml", "plan"), ("platforms.yml", "select")):
        text = files()[f".github/workflows/{name}"]
        assert f"            cat {SCRIPT}\n" in text, name
        assert "      installer: ${{ steps.installer.outputs.script }}\n" in text, name
        assert f"      installer: ${{{{ needs.{job}.outputs.installer }}}}\n" in text, name
    assert "END_OF_INSTALL_SH" not in (ROOT / SCRIPT).read_text()


def test_every_image_of_the_matrix_has_a_known_package_manager():
    """A new system needs its mirrors in the script."""
    targets = json.loads((ROOT / "tests/platforms/matrix.json").read_text())["targets"]
    systems = {target["image"].split(":")[0] for target in targets if "image" in target}
    assert systems == {"fedora", "alpine", "ubuntu", "debian", "archlinux", "opensuse/tumbleweed"}
