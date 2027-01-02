"""The bundle store of the cross-repository builds (docs/updates.md, Compatibility checks): a build
is reused only for the same commit, environment and recipe, and only when its bytes are intact."""

import io
import json
import re
import shutil
import tarfile
from pathlib import Path

import pytest

from tests.cross.support import builds

COMMIT = "a" * 40
OTHER = "b" * 40
ENVIRONMENT = {"machine": "x86_64", "image": "fedora@sha256:1", "packages": ["gcc-16-1.x86_64"]}
GLANCE = "src/plasma-glance/build-cross/bin/plasma-glance-service"


class Machine:
    """Stands for git, CMake and pip: records the commands and writes what a build would."""

    def __init__(self, monkeypatch):
        self.commands = []
        self.head = COMMIT
        self.content = b"program"
        monkeypatch.setattr(builds, "_run", self.run)

    def run(self, argv, cwd=None, env=None):
        self.commands.append(argv)
        if argv[:2] == ["git", "clone"]:
            (Path(argv[-1]) / ".git").mkdir(parents=True)
        if argv[:2] == ["cmake", "-S"]:
            build = Path(argv[argv.index("-B") + 1])
            build.mkdir(parents=True, exist_ok=True)
            (build / "CMakeCache.txt").touch()
        if argv[:2] == ["cmake", "--build"]:
            for name in ("bin/plasma-glance-service", "src/service/plasma-ambient-service"):
                program = Path(argv[2]) / name
                program.parent.mkdir(parents=True, exist_ok=True)
                program.write_bytes(self.content)
                program.chmod(0o755)
        return self.head + "\n" if argv[:2] == ["git", "rev-parse"] else ""

    def ran(self, *start):
        return [argv for argv in self.commands if argv[: len(start)] == list(start)]


@pytest.fixture
def machine(monkeypatch):
    for name in ("REFS", "COMMITS", "PLAN_COMMITS", "STORE", "WORK", "IMAGE"):
        monkeypatch.delenv(f"BIGSCREEN_CROSS_{name}", raising=False)
    return Machine(monkeypatch)


@pytest.mark.parametrize("library", ["dbus-next==0.2.3", "dbus-fast>=5.2,<6"])
def test_the_remote_gets_the_bus_library_its_checkout_declares(tmp_path, machine, monkeypatch, library):
    """dbus-next up to 0.11.4, dbus-fast since 0.11.5: the tests run with either pin."""
    run = machine.run

    def checked_out(argv, cwd=None, env=None):
        if argv[:2] == ["git", "checkout"]:
            evdev = "evdev>=1.7; sys_platform == 'linux'"
            (cwd / "pyproject.toml").write_text(f'[project]\ndependencies = ["{evdev}", "{library}"]\n')
        return run(argv, cwd, env)

    monkeypatch.setattr(builds, "_run", checked_out)
    built = builds.Builds(tmp_path).get("bigscreen-remote")
    pip = built.paths["python"].with_name("pip")
    (install,) = machine.ran(str(pip))
    assert install[-3:] == ["--no-deps", str(built.source), library]


def test_a_remote_without_a_bus_library_is_not_built(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[project]\ndependencies = ["evdev>=1.7"]\n')
    with pytest.raises(builds.BuildFailed, match="declares no single D-Bus library"):
        builds.dbus_library(tmp_path)


@pytest.fixture
def fresh_job(tmp_path, machine):
    """A new job at the same work folder path, as every CI job has: nothing left but the store."""

    def start(environment=ENVIRONMENT, recipe="recipe"):
        shutil.rmtree(tmp_path / "work", ignore_errors=True)
        machine.commands.clear()
        store = builds.Store(tmp_path / "store", environment, recipe)
        return builds.Builds(work=tmp_path / "work", jobs=1, store=store)

    return start


def only_bundle(tmp_path):
    (bundle,) = (tmp_path / "store").glob("*.tar")
    return bundle


def rewrite(bundle, change):
    """Writes the bundle again with `change(manifest, files)` applied."""
    with tarfile.open(bundle) as tar:
        content = {member.name: tar.extractfile(member).read() for member in tar}
    manifest = json.loads(content.pop("manifest.json"))
    change(manifest, content)
    with tarfile.open(bundle, "w") as tar:
        for name, data in {"manifest.json": json.dumps(manifest).encode(), **content}.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))


def test_a_cold_store_builds_and_a_second_job_reuses_the_same_bytes(fresh_job, machine, tmp_path):
    job = fresh_job()
    first = job.get("plasma-glance")
    assert first.paths["program"].read_bytes() == b"program"
    assert [(r["component"], r["action"]) for r in job.records] == [("plasma-glance", "built")]
    assert machine.ran("cmake")

    machine.content = b"never built"
    job = fresh_job()
    second = job.get("plasma-glance")
    assert not machine.ran("cmake")
    assert second.paths == first.paths
    assert second.paths["program"].read_bytes() == b"program"
    assert second.paths["program"].stat().st_mode & 0o777 == 0o755
    assert job.records[0]["action"] == "reused" and job.records[0]["commit"] == COMMIT
    assert machine.ran("git", "rev-parse")  # the sources still come from the checkout


def test_the_bundle_says_what_it_is(fresh_job, tmp_path):
    fresh_job().get("plasma-glance")
    bundle = only_bundle(tmp_path)
    assert re.fullmatch(rf"plasma-glance-{COMMIT}-[0-9a-f]{{12}}-[0-9a-f]{{12}}\.tar", bundle.name)
    with tarfile.open(bundle) as tar:
        manifest = json.load(tar.extractfile("manifest.json"))
        assert tar.getnames() == ["manifest.json", GLANCE]
    assert manifest["component"] == "plasma-glance" and manifest["commit"] == COMMIT
    assert manifest["environment"] == ENVIRONMENT and manifest["recipe"] == "recipe"
    assert list(manifest["files"]) == [GLANCE]


@pytest.mark.parametrize(
    "environment",
    [
        {**ENVIRONMENT, "machine": "aarch64"},
        {**ENVIRONMENT, "image": "fedora@sha256:2"},
        {**ENVIRONMENT, "packages": ["gcc-16-2.x86_64"]},
    ],
)
def test_another_environment_builds_again(fresh_job, machine, environment):
    fresh_job().get("plasma-glance")
    job = fresh_job(environment=environment)
    job.get("plasma-glance")
    assert machine.ran("cmake") and job.records[0]["action"] == "built"


def test_another_commit_or_recipe_builds_again(fresh_job, machine):
    fresh_job().get("plasma-glance")
    job = fresh_job(recipe="changed")
    job.get("plasma-glance")
    assert machine.ran("cmake") and job.records[0]["action"] == "built"
    machine.head = OTHER
    job = fresh_job()
    job.get("plasma-glance")
    assert machine.ran("cmake") and job.records[0]["commit"] == OTHER


def test_the_two_c_plus_plus_components_never_share_a_bundle(fresh_job, machine):
    """The same commit id and environment, another component."""
    fresh_job().get("plasma-glance")
    job = fresh_job()
    job.get("plasma-ambient")
    assert job.records[0]["action"] == "built"
    assert any("-DAMBIENT_TEST_HOOKS=ON" in argv for argv in machine.ran("cmake"))


def tamper(name):
    def change(manifest, files):
        if name == "other bytes":
            files[GLANCE] = b"changed"
        elif name == "other commit":
            manifest["commit"] = OTHER
        elif name == "other environment":
            manifest["environment"] = {**ENVIRONMENT, "machine": "aarch64"}
        elif name == "other recipe":
            manifest["recipe"] = "changed"
        elif name == "other component":
            manifest["component"] = "plasma-ambient"
        elif name == "other schema":
            manifest["schema"] = 0
        elif name == "missing file":
            files.clear()
        elif name == "extra file":
            files["src/plasma-glance/build-cross/extra"] = b""
        elif name == "outside the build folder":
            manifest["files"]["src/plasma-glance/../../x"] = manifest["files"].pop(GLANCE)
            files["src/plasma-glance/../../x"] = files.pop(GLANCE)
        elif name == "no files entry":
            del manifest["files"]

    return change


@pytest.mark.parametrize(
    "what",
    [
        "other bytes",
        "other commit",
        "other environment",
        "other recipe",
        "other component",
        "other schema",
        "missing file",
        "extra file",
        "outside the build folder",
        "no files entry",
    ],
)
def test_a_bundle_whose_content_does_not_match_its_name_is_rejected_and_rebuilt(
    fresh_job, machine, tmp_path, what
):
    fresh_job().get("plasma-glance")
    rewrite(only_bundle(tmp_path), tamper(what))
    job = fresh_job()
    machine.content = b"built again"
    assert job.get("plasma-glance").paths["program"].read_bytes() == b"built again"
    assert machine.ran("cmake")
    assert job.records[0]["action"] == "built" and "rejected" in job.records[0]["reason"]
    # The bad bundle was replaced by the new build.
    job = fresh_job()
    assert job.get("plasma-glance").paths["program"].read_bytes() == b"built again"
    assert job.records[0]["action"] == "reused"


@pytest.mark.parametrize("content", [b"", b"not a tar", b"\0" * 10240])
def test_a_truncated_bundle_is_rejected_and_rebuilt(fresh_job, machine, tmp_path, content):
    fresh_job().get("plasma-glance")
    only_bundle(tmp_path).write_bytes(content)
    job = fresh_job()
    job.get("plasma-glance")
    assert machine.ran("cmake") and "rejected" in job.records[0]["reason"]


def test_without_a_store_a_build_folder_is_reused_as_before(tmp_path, machine):
    """A developer's machine: the kept build of the same commit, no bundle anywhere."""
    for configured in (1, 0):
        machine.commands.clear()
        job = builds.Builds(work=tmp_path / "work", jobs=1)
        assert job.store is None
        job.get("plasma-glance")
        assert len(machine.ran("cmake", "-S")) == configured
        assert len(machine.ran("cmake", "--build")) == 1
    assert not list(tmp_path.rglob("*.tar"))


def test_with_a_store_nothing_left_in_the_work_folder_is_trusted(fresh_job, machine, tmp_path):
    """The kept build folder knows only its commit, not the environment it was built in."""
    builds.Builds(work=tmp_path / "work", jobs=1).get("plasma-glance")
    left = tmp_path / "work/src/plasma-glance/build-cross/left"
    left.touch()
    store = builds.Store(tmp_path / "store", ENVIRONMENT, "recipe")
    machine.commands.clear()
    builds.Builds(work=tmp_path / "work", jobs=1, store=store).get("plasma-glance")
    assert machine.ran("cmake", "-S") and not left.exists()


def test_python_components_are_installed_every_time(fresh_job, machine, tmp_path):
    for _ in range(2):
        job = fresh_job()
        job.get("bigscreen-bridge")
        assert machine.ran(str(tmp_path / "work/venv/bigscreen-bridge/bin/pip"))
        assert job.records[0]["action"] == "built"
    assert not (tmp_path / "store").exists()


def test_the_planned_commit_is_checked_out_and_no_other(tmp_path, machine, monkeypatch):
    monkeypatch.setenv("BIGSCREEN_CROSS_COMMITS", f"plasma-glance={COMMIT}")
    job = builds.Builds(work=tmp_path / "work", jobs=1)
    job.get("plasma-glance")
    # The commit itself, so a branch that moved since the plan changes nothing.
    assert machine.ran("git", "fetch")[0][-1] == COMMIT
    machine.head = OTHER
    with pytest.raises(builds.BuildFailed, match="planned"):
        builds.Builds(work=tmp_path / "other", jobs=1).get("plasma-glance")
    with pytest.raises(ValueError, match="plasma-ambient"):
        job.get("plasma-ambient")


@pytest.mark.parametrize(
    "word", ["plasma-glance=v1.0.0", f"unknown={COMMIT}", f"plasma-glance={COMMIT}0", "x"]
)
def test_planned_commits_are_parsed_strictly(word):
    with pytest.raises(ValueError, match="BIGSCREEN_CROSS_COMMITS"):
        builds.commits(word, "BIGSCREEN_CROSS_COMMITS")


def test_the_environment_names_what_a_build_depends_on(monkeypatch, tmp_path):
    installed = (
        "gcc 0:16.1-1.fc45.x86_64\nqt6-qtbase-devel 0:6.12.0-1.fc45.x86_64\n"
        "tzdata 0:1.noarch\nzlib-ng-compat-devel 0:2.x86_64\n"
    )
    monkeypatch.setattr(builds, "_run", lambda argv, **_: installed)
    monkeypatch.setattr(builds.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setenv("BIGSCREEN_CROSS_IMAGE", "fedora@sha256:1")
    monkeypatch.setenv("CXXFLAGS", "-O1")
    found = builds.environment(tmp_path)
    assert found["image"] == "fedora@sha256:1" and found["work"] == str(tmp_path)
    assert found["variables"]["CXXFLAGS"] == "-O1"
    assert found["machine"] and "libc" in found
    assert [line.split()[0] for line in found["packages"]] == [
        "gcc",
        "qt6-qtbase-devel",
        "zlib-ng-compat-devel",
    ]


def test_an_environment_that_cannot_be_identified_has_no_store(monkeypatch, tmp_path, machine):
    monkeypatch.setattr(builds.shutil, "which", lambda name: None)
    monkeypatch.setenv("BIGSCREEN_CROSS_STORE", str(tmp_path / "store"))
    assert builds.environment(tmp_path) is None
    assert builds.Builds(work=tmp_path / "work", jobs=1).store is None


def test_import_takes_only_intact_bundles(fresh_job, tmp_path):
    fresh_job().get("plasma-glance")
    fresh_job().get("plasma-ambient")
    downloaded = tmp_path / "downloaded" / "files-cross-tested-integration"
    downloaded.parent.mkdir()
    (tmp_path / "store").rename(downloaded)
    rewrite(next(downloaded.glob("plasma-ambient-*.tar")), lambda manifest, files: files.clear())
    store = builds.Store(tmp_path / "store", ENVIRONMENT, "recipe")
    assert store.take(downloaded.parent) == 1
    assert only_bundle(tmp_path).name.startswith("plasma-glance-")
    assert fresh_job().get("plasma-glance").paths["program"].read_bytes() == b"program"
    assert builds.Store(tmp_path / "none", ENVIRONMENT, "recipe").take(tmp_path / "absent") == 0


def test_prune_keeps_the_planned_bundles_of_this_environment(fresh_job, machine, tmp_path):
    fresh_job().get("plasma-glance")
    fresh_job(recipe="old").get("plasma-glance")
    machine.head = OTHER
    fresh_job().get("plasma-glance")
    store = builds.Store(tmp_path / "store", ENVIRONMENT, "recipe")
    assert len(list(store.folder.glob("*.tar"))) == 3
    assert store.prune([("plasma-glance", COMMIT), ("plasma-ambient", OTHER)]) == 2
    assert only_bundle(tmp_path) == store.path("plasma-glance", COMMIT)


def test_the_command_line_refuses_to_prune_without_a_plan(monkeypatch, tmp_path, machine):
    monkeypatch.setattr(builds, "environment", lambda work: ENVIRONMENT)
    monkeypatch.setenv("BIGSCREEN_CROSS_STORE", str(tmp_path / "store"))
    with pytest.raises(ValueError, match="BIGSCREEN_CROSS_PLAN_COMMITS"):
        builds.main(["prune"])
    monkeypatch.setenv("BIGSCREEN_CROSS_PLAN_COMMITS", f"plasma-glance={COMMIT}")
    assert builds.main(["prune"]) == 0
    assert builds.main(["import", str(tmp_path / "absent")]) == 0
    assert builds.main([]) == 2


def test_each_component_is_timed_and_listed(tmp_path, machine):
    job = builds.Builds(work=tmp_path / "work", jobs=1)
    job.get("plasma-glance")
    job.get("plasma-glance")
    (record,) = job.records
    assert record["seconds"] >= 0 and record["checkout_seconds"] >= 0
    assert json.loads((tmp_path / "work/cross-builds.json").read_text()) == [record]
    assert re.fullmatch(
        rf"cross: built plasma-glance {re.escape(job.refs['plasma-glance'])} at {COMMIT}"
        r" in \d+\.\d s \(checkout \d+\.\d s\)",
        builds.line(record),
    )


def test_the_key_command_prints_everything_a_bundle_depends_on(monkeypatch, tmp_path, machine, capsys):
    """The Actions cache is keyed by it: an entry whose bundles would be refused is never restored."""
    monkeypatch.setenv("BIGSCREEN_CROSS_STORE", str(tmp_path / "store"))
    monkeypatch.setattr(builds, "environment", lambda work: ENVIRONMENT)
    assert builds.main(["key"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed == {"schema": builds.SCHEMA, "environment": ENVIRONMENT, "recipe": builds.recipe()}
    monkeypatch.setattr(builds, "environment", lambda work: None)
    assert builds.main(["key"]) == 1
