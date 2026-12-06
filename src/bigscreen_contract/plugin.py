"""The pytest plugin: `pytest -p bigscreen_contract.plugin --pyargs bigscreen_contract.suite ...`.

Every check becomes one test case named after its id, so each is a row in the caller's JUnit file.
`bigscreen-contract check` builds this command line; a repository may also run it directly.
"""

from __future__ import annotations

import shlex

import pytest

from .registry import select
from .runtime import Options, Runtime, SetupError, parse_env


def pytest_addoption(parser: pytest.Parser) -> None:
    group = parser.getgroup("bigscreen-contract", "Plasma Bigscreen contract kit")
    group.addoption("--contract-component", help="glance, ambient or assist")
    group.addoption(
        "--contract-launch", help="the component's command line (split like a shell, run without one)"
    )
    group.addoption(
        "--contract-env", action="append", default=[], help="KEY=VALUE for the launched component"
    )
    group.addoption("--contract-bus-address", help="use this bus instead of a private one")
    group.addoption("--contract-session", action="store_true", help="use DBUS_SESSION_BUS_ADDRESS")
    group.addoption("--contract-bus-name", help="the component's bus name, if not the contract's")
    group.addoption("--contract-trusted-origin", help="an origin the component trusts")
    group.addoption("--contract-no-bridge", action="store_true", help="do not put a fake bridge on the bus")
    group.addoption(
        "--contract-no-lock", action="store_true", help="do not put a fake screensaver on the bus"
    )
    group.addoption(
        "--contract-launch-timeout", type=float, default=15.0, help="seconds to wait for the name"
    )


def options_from(config: pytest.Config) -> Options:
    component = config.getoption("--contract-component")
    if not component:
        raise pytest.UsageError("--contract-component is required (glance, ambient or assist)")
    launch = config.getoption("--contract-launch")
    try:
        env = parse_env(config.getoption("--contract-env"))
    except SetupError as error:
        raise pytest.UsageError(str(error)) from None
    return Options(
        component=component,
        launch=shlex.split(launch) if launch else None,
        env=env,
        bus_address=config.getoption("--contract-bus-address"),
        session=config.getoption("--contract-session"),
        bus_name=config.getoption("--contract-bus-name"),
        trusted_origin=config.getoption("--contract-trusted-origin"),
        bridge=not config.getoption("--contract-no-bridge"),
        lock=not config.getoption("--contract-no-lock"),
        launch_timeout=config.getoption("--contract-launch-timeout"),
    )


def pytest_generate_tests(metafunc: pytest.Metafunc) -> None:
    if "contract_check" in metafunc.fixturenames:
        options = options_from(metafunc.config)
        checks = select(options.component)
        if not checks:
            raise pytest.UsageError(f"unknown component {options.component!r}")
        metafunc.parametrize("contract_check", checks, ids=[c.id for c in checks])


@pytest.fixture(scope="session")
def contract_runtime(request: pytest.FixtureRequest):
    try:
        runtime = Runtime(options_from(request.config))
        runtime.start()
    except SetupError as error:
        pytest.exit(f"bigscreen-contract: {error}", returncode=3)
    yield runtime
    runtime.stop()
