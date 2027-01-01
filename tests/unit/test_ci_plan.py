"""What a pull request is tested on: .github/ci-plan.toml, tests/platforms/matrix.json and the
workflows that use them. The shared change-plan action reads the rules; `planned` follows the same
documented ones for the examples here. The action itself fails for a file no class knows."""

import ast
import importlib.util
import json
import re
import tomllib
from pathlib import Path

import pytest

from tests.platforms import run

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("suite_legs", ROOT / "packaging/legs.py")
legs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(legs)
RULES = tomllib.loads((ROOT / ".github/ci-plan.toml").read_text())
MATRIX = json.loads((ROOT / "tests/platforms/matrix.json").read_text())["targets"]
TARGETS = {entry["id"]: entry for entry in MATRIX}
WORKFLOWS = {path.name: path.read_text() for path in (ROOT / ".github/workflows").glob("*.yml")}
TIER = RULES["tiers"]["pr"]
RUNNABLE = [entry for entry in MATRIX if "blocker" not in entry]

PYTHON = {"python-3.14", "python-3.15"}
INSTALL = {"fedora-45", "alpine-3.25", "ubuntu-24.04"}
LIFE = INSTALL | PYTHON | {"no-os-release", "systemd", "runit", "dinit"}
CROSS = {"cross-tested"}


def matches(glob: str, path: str) -> bool:
    parts = re.split(r"(\*\*/|\*\*|\*)", glob)
    known = {"**/": "(?:.*/)?", "**": ".*", "*": "[^/]*"}
    return bool(re.fullmatch("".join(known.get(part) or re.escape(part) for part in parts), path))


def classes(path: str) -> list[dict]:
    found = [c for c in RULES["classes"].values() if any(matches(g, path) for g in c.get("paths", ()))]
    return found or [RULES["classes"]["unknown"]]


def planned(*paths: str) -> set[str]:
    found = [each for path in paths for each in classes(path)]
    if any(each.get("plan") == "expand" for each in found):
        return set(TIER)
    needs = [
        need
        for each in found
        for name in each.get("capabilities", ())
        for need in RULES["capabilities"][name]["needs"]
    ]
    return {next(i for i in TIER if set(need["tags"]) <= set(TARGETS[i]["tags"])) for need in needs}


@pytest.mark.parametrize(
    ("paths", "expected"),
    [
        (["docs/updates.md", "README.md", "LICENSE"], set()),
        (["docs/screenshots/couchside.png"], set()),
        (["src/bigscreen_suite/fetch.py"], INSTALL | PYTHON),
        (["docs/install.md", "src/bigscreen_suite/fetch.py"], INSTALL | PYTHON),
        (["src/bigscreen_suite/probe.py"], LIFE),
        (["src/bigscreen_suite/services/runit.py"], LIFE),
        (["src/bigscreen_suite/data/requirements.json"], LIFE),
        (["src/bigscreen_contract/bus.py"], PYTHON | CROSS | {"alpine-3.25"}),
        (["versions.toml"], INSTALL | PYTHON | CROSS),
        (["tests/cross/test_glance.py"], CROSS),
        (["tests/unit/test_spec.py"], PYTHON),
        (["tests/integration/test_services.py"], LIFE),
        ([".github/ci-plan.toml"], set(TIER)),
        ([".github/workflows/ci.yml"], set(TIER)),
        (["tests/platforms/matrix.json"], set(TIER)),
        (["tests/platforms/setup.sh"], set(TIER)),
        (["packaging/legs.py"], set(TIER)),
        (["packaging/build_release.py"], set(TIER)),
        (["pyproject.toml"], set(TIER)),
        (["src/bigscreen_suite/new.py"], set(TIER)),
        (["somewhere/new.xyz"], set(TIER)),
        (["docs/a.md", "somewhere/new.xyz"], set(TIER)),
    ],
)
def test_a_change_is_tested_on_the_systems_it_can_matter_to(paths, expected):
    assert planned(*paths) == expected


def test_every_part_of_the_kit_the_cross_tests_use_runs_them():
    """And they use nothing of the installer, whose changes do without them."""
    used = set()
    for file in (ROOT / "tests/cross").rglob("*.py"):
        for node in ast.walk(ast.parse(file.read_text())):
            if isinstance(node, ast.ImportFrom) and node.level == 0:
                used.add(node.module)
            elif isinstance(node, ast.Import):
                used.update(name.name for name in node.names)
    own = {
        name for name in used if name.partition(".")[0] in ("bigscreen_suite", "bigscreen_contract", "tests")
    }
    assert any(name.startswith("bigscreen_contract") for name in own)
    for name in own:
        path = name.replace(".", "/")
        path = f"{path}/x.py" if name.startswith("tests") else f"src/{path}.py"
        assert path.startswith("tests/cross/") or planned(path) >= CROSS, name


def test_what_a_pull_request_is_tested_on_can_run():
    assert all(entry in RUNNABLE for entry in (TARGETS[name] for name in TIER))


@pytest.mark.parametrize("entry", RUNNABLE, ids=lambda entry: entry["id"])
def test_every_target_has_what_its_job_needs(entry):
    assert entry["interval_days"] <= entry["max_age_days"]
    if entry["method"] == "cross":
        assert entry["id"] == "cross-tested"
        with pytest.raises(SystemExit):
            run.target(entry["id"])
        return
    assert run.target(entry["id"]) == entry
    command = run.test(entry, "/results")
    if entry["method"] == "service-manager":
        assert f"    {entry['id']}) image=" in (ROOT / "tests/platforms/services.sh").read_text()
        assert command[1:] == [str(ROOT / "tests/platforms/services.sh"), entry["id"], "/results"]
        assert run.setup(entry) == ["true"] and run.environment(entry) == {}
        return
    assert command[-1] == "--junitxml=/results/integration.xml"
    for name in entry["tests"]:
        assert name.startswith("-") or list(ROOT.glob(name)), name
    # The file platform-legs.yml expects results of.
    services = {"python": "component/test_suite_services", "container": "integration/test_services"}
    files = [
        str(path.relative_to(ROOT)) for name in entry["tests"] if name[0] != "-" for path in ROOT.glob(name)
    ]
    wanted = f"tests/{services[entry['method']]}.py"
    assert any(wanted == file or wanted.startswith(f"{file}/") for file in files)
    if entry["method"] == "container":
        assert json.loads(run.environment(entry)["PLATFORM_EXPECT"]) == entry["expect"]


def test_the_system_without_a_name_loses_it_in_its_setup():
    assert run.setup(TARGETS["no-os-release"])[2] == "--without-os-release"
    assert "--without-os-release" not in run.setup(TARGETS["fedora-45"])


def test_a_target_that_cannot_run_is_refused():
    for name in ("neon-television", "nobody"):
        with pytest.raises(SystemExit):
            run.target(name)


def leg(name, method="container"):
    return {"id": name, "method": method}


def test_the_plan_is_split_into_the_containers_and_the_cross_tests():
    def split(*chosen):
        return dict(line.split("=", 1) for line in legs.split(json.dumps({"include": chosen})).splitlines())

    cross = leg("cross-tested", "cross")
    assert split() == {"containers": "", "cross": "false"}
    assert split(cross) == {"containers": "", "cross": "true"}
    assert split(leg("a"), cross) == {
        "containers": '{"include":[{"id":"a","method":"container"}]}',
        "cross": "true",
    }
    assert split(leg("a"))["cross"] == "false"


def job(file, name):
    return re.split(r"(?m)^  [\w-]+:\n", WORKFLOWS[file].split(f"\n  {name}:\n")[1])[0]


def test_the_report_needs_what_was_planned():
    text = job("ci.yml", "report")
    assert set(re.search(r"needs: \[(.*)\]", text)[1].split(", ")) == {
        "ci",
        "plan",
        "platforms",
        "cross",
        "package",
    }
    assert "required-results: ${{ needs.plan.outputs.required-results }}" in text
    assert "required-results: ${{ needs.select.outputs.required-results }}" in job("platforms.yml", "results")


def test_only_the_planned_jobs_can_be_left_out():
    conditions = {
        name: re.findall(r"^    if: (.*)$", job("ci.yml", name), re.M) for name in ("ci", "plan", "package")
    }
    assert conditions == {"ci": [], "plan": [], "package": []}
    assert "if: needs.plan.outputs.cross == 'true'" in job("ci.yml", "cross")
    assert "if: needs.plan.outputs.containers != ''" in job("ci.yml", "platforms")


def test_a_leg_the_plan_left_out_does_not_stop_a_release():
    """GitHub skips a job when any job before it in the chain was skipped, unless its condition
    uses a status function. `platforms` is skipped on a push, so each release job has to say what
    it waits for, and may only go on after a success."""
    waits = {"version": ["report"], "build": ["version"], "publish": ["version", "build"]}
    for name, before in waits.items():
        condition = " ".join(re.search(r"(?ms)^    if: (.*?)^    \w", job("ci.yml", name))[1].split())
        assert "!cancelled()" in condition, name
        assert "always()" not in condition and "failure()" not in condition, name
        for each in before:
            assert f"needs.{each}.result == 'success'" in condition, (name, each)
    version = " ".join(job("ci.yml", "version").split())
    assert "github.event_name == 'push'" in version
    assert "github.ref_name == github.event.repository.default_branch" in version
    for name in ("build", "publish"):
        assert "needs.version.outputs.release == 'true'" in " ".join(job("ci.yml", name).split())


def test_a_release_always_runs_the_cross_tests():
    text = job("ci.yml", "plan")
    assert "force: ${{ (github.event_name == 'push' || inputs.refs) && 'cross-tested' || '' }}" in text


def test_ci_checks_the_number_of_targets_a_night_that_platforms_uses():
    assert (
        len({re.search(r'max-legs: "(\d+)"', WORKFLOWS[name])[1] for name in ("ci.yml", "platforms.yml")})
        == 1
    )


def test_the_outage_drill_only_cuts_neon_off_and_never_for_a_pull_request():
    text = WORKFLOWS["neon-outage.yml"]
    triggers = text.split("\non:\n")[1].split("\nconcurrency:")[0]
    assert re.findall(r"^  (\w+):", triggers, re.M) == ["schedule", "workflow_dispatch"]
    hosts = text.split("blackhole-hosts: |\n")[1].split()
    forbidden = re.search(r"forbid-hosts: \|\n((?: {8}\S+\n)+)", WORKFLOWS["ci.yml"])[1].split()
    assert hosts == [entry for entry in forbidden if "/" not in entry]
    assert "neon.kde.org" not in text.split("blackhole-hosts: |\n")[0]
    assert "blackhole-hosts: ${{ inputs.blackhole-hosts }}" in WORKFLOWS["cross.yml"]


def test_the_results_a_platform_must_have_are_named_by_file():
    """As the report counts them; a test's own name would never be found."""
    line = re.search(r"expected-integration: (.*)", WORKFLOWS["platform-legs.yml"])[1]
    names = re.findall(r"'(tests\.[\w.]+)'", line)
    assert len(names) == 2
    for name in names:
        assert (ROOT / f"{name.replace('.', '/')}.py").is_file(), name
