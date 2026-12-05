"""The installed command line against the fakes running as separate processes."""

import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

SCRIPT = shutil.which("bigscreen-contract") or str(Path(sys.executable).with_name("bigscreen-contract"))


@pytest.mark.parametrize("component", ["glance", "ambient", "assist"])
def test_the_installed_kit_passes_each_fake(component, tmp_path):
    report = tmp_path / f"{component}.xml"
    origin = "http://127.0.0.1:9"
    launch = f"{SCRIPT} fake {component} --session" + (
        f" --trusted-origin {origin}" if component == "glance" else ""
    )
    done = subprocess.run(
        [
            SCRIPT,
            "check",
            component,
            "--launch",
            launch,
            "--trusted-origin",
            origin,
            "--junitxml",
            str(report),
        ],
        capture_output=True,
        text=True,
        timeout=600,
    )
    assert done.returncode == 0, done.stdout[-4000:] + done.stderr[-2000:]
    root = ET.parse(report).getroot()
    cases = list(root.iter("testcase"))
    assert cases and all(case.find("failure") is None and case.find("error") is None for case in cases)
    skipped = [case.get("name") for case in cases if case.find("skipped") is not None]
    assert skipped == [], skipped


def test_the_module_runs_as_a_program():
    done = subprocess.run(
        [sys.executable, "-m", "bigscreen_contract", "list", "glance"], capture_output=True, text=True
    )
    assert done.returncode == 0 and "g5.interruption" in done.stdout
