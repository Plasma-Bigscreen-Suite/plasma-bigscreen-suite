"""The contract kit against each real component of the set, one test per check (plan task 23).

Each component runs under the kit's own Runtime: a private bus of its own, the fake bridge and
screen saver (the kit's checks inspect what Glance asks of them), the component started from its
build with the same settings as in the other tests. A failing check here is a finding against that
component."""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path

import pytest

from bigscreen_contract.registry import load, select
from bigscreen_contract.runtime import Options, Runtime

from .support.television import HERE

GLANCE_ORIGIN = "http://127.0.0.1:8123"  # nothing listens there; Glance only has to trust it
CHECKS = [
    (component, check.id) for component in ("glance", "ambient", "assist") for check in select(component)
]


def options(component: str, built, folder: Path) -> Options:
    if component == "glance":
        settings = folder / "config" / "plasma-glance"
        settings.mkdir(parents=True)
        (settings / "settings.json").write_text(json.dumps({"trusted_origins": [GLANCE_ORIGIN]}))
        return Options(
            "glance",
            launch=[str(built["plasma-glance"].paths["program"])],
            env={"XDG_CONFIG_HOME": str(folder / "config")},
            trusted_origin=GLANCE_ORIGIN,
        )
    if component == "ambient":
        endpoints = built["plasma-ambient"].paths["endpoints"]
        return Options(
            "ambient",
            launch=[str(built["plasma-ambient"].paths["program"])],
            env={"PLASMA_AMBIENT_ENDPOINTS": str(endpoints)},
        )
    assist = built["plasma-assist"]
    return Options(
        "assist",
        launch=[str(assist.paths["python"]), str(HERE / "assist_launch.py")],
        env={"PYTHONPATH": str(assist.source)},
    )


@pytest.fixture(scope="module")
def runtimes(built):
    started: dict[str, Runtime] = {}
    folder = Path(tempfile.mkdtemp(prefix="bigscreen-cross-kit-"))

    def get(component: str) -> Runtime:
        if component not in started:
            runtime = Runtime(options(component, built, folder / component))
            runtime.start()
            started[component] = runtime
        return started[component]

    yield get
    for runtime in started.values():
        runtime.stop()
    shutil.rmtree(folder, ignore_errors=True)


@pytest.mark.parametrize(("component", "check_id"), CHECKS, ids=[f"{c}:{i}" for c, i in CHECKS])
def test_contract(runtimes, component, check_id):
    result = runtimes(component).run(load()[check_id])
    if result.status == "skipped":
        pytest.skip(result.detail)
    assert result.status == "passed", f"{component} {check_id}: {result.detail}"
