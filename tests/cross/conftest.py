"""Fixtures of the cross-repository tests: the builds (once per run) and one television per test.

Run: `python -m pytest tests/cross`. It needs network access (git clone), the build tools of the
components (cmake, a C++ compiler, Qt 6 and LayerShellQt development files), `python3-venv` and
`dbus-daemon`; support/setup-fedora.sh installs them in CI's container. Without `dbus-daemon`
everything here is skipped, except in CI, where it fails.
"""

from __future__ import annotations

import os
import shutil

import pytest

from .support.builds import Builds, branch_builds, line
from .support.television import Television

REPOSITORIES = ("bigscreen-bridge", "plasma-glance", "plasma-ambient", "plasma-assist", "bigscreen-remote")


def pytest_report_header(config):
    builds = Builds()
    lines = [f"cross: {name} at {ref}" for name, ref in builds.refs.items()]
    if branch_builds():
        lines.insert(0, "cross: branch builds, not a released set")
    return lines


BUILT: dict = {}
RECORDS: list[dict] = []


@pytest.fixture(scope="session")
def dbus_daemon():
    if shutil.which("dbus-daemon") is None:
        if os.environ.get("CI"):
            pytest.fail("needs dbus-daemon")
        pytest.skip("needs dbus-daemon")


@pytest.fixture(scope="session")
def built(dbus_daemon):
    builds = Builds()
    builds.records = RECORDS
    BUILT.update({name: builds.get(name) for name in REPOSITORIES})
    return BUILT


def pytest_terminal_summary(terminalreporter):
    for record in RECORDS:
        if "seconds" in record:  # else its build failed, and the tests' errors say how
            terminalreporter.write_line(line(record))


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_runtest_makereport(item, call):
    report = yield
    setattr(item, f"report_{report.when}", report)
    return report


@pytest.fixture
async def television(built, request):
    """A television that is not started yet: call `await television.start(...)`."""
    tv = Television(built)
    try:
        yield tv
    finally:
        failed = getattr(request.node, "report_call", None)
        if failed is not None and failed.failed:
            print(tv.logs())
        await tv.close()
