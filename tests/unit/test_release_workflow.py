"""The release files are checked before they are uploaded: packaging/check_release.sh."""

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CI = (ROOT / ".github/workflows/ci.yml").read_text()
VERSION = "1.2.3"
FILES = (
    f"bigscreen-suite-{VERSION}.pyz",
    "get.sh",
    "bigscreen_probe.py",
    f"plasma_bigscreen_suite-{VERSION}-py3-none-any.whl",
    f"plasma_bigscreen_suite-{VERSION}.tar.gz",
)


def job(name):
    return re.split(r"(?m)^  \w+:\n", CI.split(f"\n  {name}:\n")[1])[0]


@pytest.mark.parametrize("name", ["package", "build"])
def test_both_jobs_check_the_files_they_built(name):
    text = job(name)
    assert text.index("packaging/build_release.py") < text.index("packaging/check_release.sh")


def test_the_release_is_uploaded_only_after_its_check():
    text = job("build")
    assert text.index("packaging/check_release.sh") < text.index("actions/upload-artifact@")


def checksums(folder):
    listed = subprocess.run(["sha256sum", *FILES], cwd=folder, capture_output=True, text=True, check=True)
    (folder / "SHA256SUMS").write_text(listed.stdout)


@pytest.fixture
def release(tmp_path):
    for name in FILES:
        (tmp_path / name).write_text("content\n")
    (tmp_path / FILES[0]).write_text(f"print({VERSION!r})\n")
    checksums(tmp_path)
    return tmp_path


def check(folder):
    script = ROOT / "packaging/check_release.sh"
    return subprocess.run(["sh", script, folder, VERSION], capture_output=True, text=True, check=False)


def test_good_files_pass(release):
    result = check(release)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("name", FILES)
def test_a_changed_or_missing_file_fails(release, name):
    (release / name).write_text("changed\n")
    assert check(release).returncode != 0
    (release / name).unlink()
    assert check(release).returncode != 0


@pytest.mark.parametrize("name", FILES)
def test_a_file_without_a_checksum_fails(release, name):
    sums = release / "SHA256SUMS"
    sums.write_text(
        "".join(line for line in sums.read_text().splitlines(True) if not line.endswith(f" {name}\n"))
    )
    result = check(release)
    assert result.returncode != 0 and name in result.stderr


def test_a_program_of_another_version_fails(release):
    (release / FILES[0]).write_text("print('0.0.0')\n")
    checksums(release)
    result = check(release)
    assert result.returncode != 0 and "0.0.0" in result.stderr
