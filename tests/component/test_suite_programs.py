"""Which compiled programs of a release are used here, read and never run (docs/contracts.md,
section 18): what fits, what is passed over and why, and the build from source instead."""

import json

import pytest

from bigscreen_suite import install, probe, state
from bigscreen_suite.context import Context
from bigscreen_suite.system import System
from tests.component.suite_support import television
from tests.fixtures import platforms
from tests.fixtures import programs as made
from tests.fixtures.platforms import ARM, MUSL, elf, qt_note

ASSET = "plasma-glance-1.0.0-{}.tar.gz".format
X86 = ASSET("x86_64")


@pytest.fixture
def tv(tmp_path, release_server):
    """KDE neon's files as the system, and a television that notes what each installer was told."""
    tv = television(tmp_path, release_server)
    tv.on = lambda name, change=lambda tree: None: _system(tv, tmp_path, name, change)
    tv.on("neon")
    tv.told = []
    run = tv.ctx.system.script

    def script(path, args, env):
        tv.told.append((path.parent.name, args, dict(env)))
        return run(path, args, env)

    tv.ctx.system.script = script
    return tv


def _system(tv, tmp_path, name, change) -> None:
    root = tmp_path / f"root-{name}-{len(list(tmp_path.iterdir()))}"
    platforms.ALL[name](root)
    change(platforms.Tree(root))
    tv.ctx.system.environ["BIGSCREEN_PROBE_ROOT"] = str(root)


def glance(tv, code: int = 0, **more) -> dict:
    """Install Glance; what install.json says of its programs."""
    assert install.install(tv.ctx, "glance", True, None) == code
    return state.read(tv.ctx.paths.state / "install.json")["programs"].get("plasma-glance", {})


def give(server, data: bytes) -> None:
    made.publish(server, data=data, repos=["plasma-glance"])


def test_programs_that_fit_are_left_to_the_installer(tv, release_server):
    made.publish(release_server)
    assert install.install(tv.ctx, None, True, None) == 0
    record = state.read(tv.ctx.paths.state / "install.json")
    assert set(record["programs"]) == set(made.PROGRAMS)
    assert {tuple(p["refused"]) for p in record["programs"].values()} == {()}
    assert {p["from"] for p in record["programs"].values()} == {"prebuilt"}
    for _, args, env in tv.told:
        assert "--from-source" not in args and "PLASMA_AMBIENT_FORCE_SOURCE" not in env
    assert "fit this system" not in tv.text


def test_each_component_is_told_to_build_in_its_own_way(tv, release_server):
    made.publish(release_server, data=made.program(machine=ARM))
    assert install.install(tv.ctx, "glance,ambient,assist", True, None) == 0
    (_, glance, _), (_, ambient, env), (_, assist, _) = tv.told
    assert "--from-source" in glance
    assert "--from-source" not in ambient and env["PLASMA_AMBIENT_FORCE_SOURCE"] == "1"
    assert assist[-2:] == ["--overlay", ""]
    assert tv.text.count("it is built here from the release's source instead") == 3


@pytest.mark.parametrize(
    ("data", "code", "why"),
    [
        (made.program(machine=ARM), "binary.machine-mismatch", "aarch64"),
        (made.program(bits=32, machine=3), "binary.machine-mismatch", ""),
        (made.program(interpreter=MUSL), "binary.libc-mismatch", "it is for musl and this system has glibc"),
        (made.program({"libc.so.6": ["GLIBC_2.43"]}), "binary.version-missing", "GLIBC_2.43"),
        (
            made.program({"libQt6Core.so.6": ["Qt_6", "Qt_6.13_PRIVATE_API"]}),
            "qt.private-api-tag",
            "Qt_6.13_PRIVATE_API",
        ),
        (made.program({"libnowhere.so.1": []}), "binary.library-missing", "libnowhere.so.1"),
        (made.program()[:90], "binary.unreadable", "damaged or cut off"),
        (elf(soname="libplug.so", tail=qt_note(6, 13)), "qt.older-than-build", "built for Qt 6.13"),
        (
            elf(
                soname="libplug.so",
                needed=["libQt6Core.so.6"],
                requires={"libQt6Core.so.6": ["Qt_6_PRIVATE_API"]},
                tail=qt_note(6, 11),
            ),
            "qt.private-api-tag",
            "private symbols of Qt 6.11",
        ),
    ],
    ids=[
        "arm",
        "32-bit",
        "musl",
        "new-libc",
        "private-tag",
        "library",
        "cut-off",
        "new-qt",
        "private-plugin",
    ],
)
def test_a_program_that_cannot_run_here_is_built_instead(tv, release_server, data, code, why):
    give(release_server, data)
    said = glance(tv)
    assert (said["from"], said["refused"]) == ("build", [code])
    assert "plasma-glance: its released programs do not fit this system: " in tv.text
    assert why in tv.text
    assert "--from-source" in tv.told[0][1]


def test_what_a_weak_reference_misses_and_other_files_do_not_matter(tv, release_server):
    weak = bytearray(made.program({"libc.so.6": ["GLIBC_9.9"]}))
    at = weak.rindex(b"GLIBC_9.9")  # the version table comes after the names
    table = weak.index(b"\x00\x00\x00\x00\x00\x00\x02\x00", at)
    weak[table + 4] = 2
    files = {
        "plasma-glance-1.0.0/bin/plasma-glance": bytes(weak),
        "plasma-glance-1.0.0/bin/script": b"#!/bin/sh\n",
        "plasma-glance-1.0.0/lib/other.so": "plugin.so",
        "plasma-glance-1.0.0/lib/plugin.so": elf(soname="plugin.so", tail=qt_note(6, 8)),
    }
    made.add(release_server, "plasma-glance", "1.0.0", {X86: made.pack(files)})
    assert glance(tv)["from"] == "prebuilt"


def test_no_way_to_build_here_says_what_is_missing(tv, release_server):
    give(release_server, made.program(machine=ARM))
    facts = platforms.look("neon")["facts"]
    facts["build"]["cmake"] = probe.fact(False)
    tv.has(facts)
    assert glance(tv, 1) == {"version": "1.0.0", "from": "build", "refused": ["binary.machine-mismatch"]}
    assert "plasma-glance: not installed: building it here needs these first:" in tv.text
    assert "    sudo apt install" in tv.text
    assert tv.installs() == []


def test_the_one_archive_of_todays_releases_is_for_x86_64(tv, release_server):
    made.publish(release_server, repos=["plasma-glance"])

    def arm(tree):
        tree.remove("/usr/bin/python3.12")
        tree.file("/usr/bin/python3.12", elf(machine=ARM, interpreter="/lib/ld-linux-aarch64.so.1"), 0o755)

    tv.on("neon", arm)
    before = len(release_server.requests)
    assert glance(tv)["from"] == "build"
    asked = release_server.requests[before:]
    assert not [path for path in asked if path.endswith(".tar.gz")], "not even downloaded"


def test_a_damaged_download_is_refused_and_nothing_runs(tv, release_server):
    made.publish(release_server, repos=["plasma-glance"])
    release_server.releases["plasma-glance"]["v1.0.0"][X86] += b"x"
    assert glance(tv, 1) == {}
    assert "plasma-glance: refused, nothing was run: " in tv.text
    assert tv.installs() == []


@pytest.mark.parametrize("bad", ["not an archive", "leads out"])
def test_an_archive_that_cannot_be_unpacked_safely(tv, release_server, bad):
    data = b"no archive" if bad == "not an archive" else made.pack({"../../outside": b"x"})
    made.add(release_server, "plasma-glance", "1.0.0", {X86: data})
    glance(tv, 1)
    assert f"{X86} cannot be unpacked" in tv.text
    assert tv.installs() == []


def test_an_archive_too_large_to_be_one(tv, release_server, monkeypatch):
    monkeypatch.setattr("bigscreen_suite.programs.MOST", 10)
    made.publish(release_server, repos=["plasma-glance"])
    glance(tv, 1)
    assert "unpacks to more than 10 bytes" in tv.text


# Releases that say what their builds are for.


def described(server, *builds) -> dict:
    """artifacts.json and its archives: (name, program, what the entry says otherwise)."""
    files, entries = {}, []
    for name, data, about in builds:
        archive = made.archive("plasma-glance", "1.0.0", data)
        files[ASSET(name)] = archive
        entries.append(made.entry(ASSET(name), archive, **about))
    files["artifacts.json"] = made.manifest("plasma-glance", "1.0.0", entries)
    made.add(server, "plasma-glance", "1.0.0", files)
    return files


def target(**about) -> dict:
    return {**made.entry("", b"")["target"], **about}


OTHERS = {
    "arm": ({"target": target(machine="aarch64")}, "binary.machine-mismatch"),
    "musl": ({"target": target(libc={"kind": "musl"}), "loader": MUSL}, "binary.libc-mismatch"),
    "libc-kind": ({"target": target(libc={"kind": "musl"}), "loader": ""}, "binary.libc-mismatch"),
    "newer-libc": ({"target": target(libc={"kind": "glibc", "min": "2.43"})}, "binary.version-missing"),
    "level": ({"target": target(cpu_level="x86-64-v4")}, "binary.machine-mismatch"),
    "newer-qt": ({"qt": {"min": "6.13"}}, "qt.too-old"),
    "need": ({"needs": [{"soname": "libnowhere.so.1", "versions": []}]}, "binary.library-missing"),
}


@pytest.mark.parametrize(("about", "code"), OTHERS.values(), ids=OTHERS)
def test_the_first_build_that_fits_is_chosen_and_named(tv, release_server, about, code):
    described(release_server, ("other", None, about), ("x86_64-glibc", None, {}))
    before = len(release_server.requests)
    said = glance(tv)
    assert (said["from"], said["refused"]) == ("prebuilt", [code])
    asked = [path.rpartition("/")[2] for path in release_server.requests[before:]]
    assert ASSET("other") not in asked, "what does not fit is not downloaded"
    ((_, args, env),) = tv.told
    assert env["BIGSCREEN_ARTIFACT"].endswith("/" + ASSET("x86_64-glibc"))
    assert "--from-source" not in args


def test_a_build_that_is_not_what_it_is_said_to_be(tv, release_server):
    described(release_server, ("lies", made.program(interpreter=MUSL), {}))
    said = glance(tv)
    assert said == {
        "version": "1.0.0",
        "from": "build",
        "refused": ["binary.manifest-mismatch", "binary.libc-mismatch"],
    }
    assert "BIGSCREEN_ARTIFACT" not in tv.told[0][2]


def test_the_manifests_checksum_counts_too(tv, release_server):
    files = described(release_server, ("x86_64", None, {"sha256": "0" * 64}))
    assert ASSET("x86_64") in files
    assert glance(tv, 1) == {}
    assert "refused, nothing was run" in tv.text


@pytest.mark.parametrize(
    "change",
    [
        lambda m: m.update(schema=2),
        lambda m: m.update(component="plasma-ambient"),
        lambda m: m["artifacts"][0].pop("needs"),
        lambda m: m["artifacts"][0].update(asset="../x"),
        lambda m: m["artifacts"][0].update(loader=5),
        lambda m: m.pop("artifacts"),
        lambda m: m.update(artifacts=[7]),
    ],
)
def test_a_manifest_this_suite_cannot_read(tv, release_server, change):
    raw = json.loads(described(release_server, ("x86_64", None, {}))["artifacts.json"])
    change(raw)
    made.add(release_server, "plasma-glance", "1.0.0", {"artifacts.json": json.dumps(raw).encode()})
    glance(tv, 1)
    assert "refused, nothing was run: artifacts.json of plasma-glance cannot be used" in tv.text


def test_a_musl_system_takes_the_musl_build_whatever_its_name(tv, release_server):
    needs = {"libc.musl-x86_64.so.1": []}
    data = made.program(needs, interpreter=MUSL)
    about = {
        "target": target(libc={"kind": "musl", "min": "1.2.5"}),
        "loader": MUSL,
        "needs": [{"soname": name, "versions": []} for name in needs],
    }
    described(release_server, ("glibc", None, {}), ("musl", data, about))
    tv.on("alpine")
    tv.runs_on("alpine")
    said = glance(tv)
    assert (said["from"], said["refused"]) == ("prebuilt", ["binary.libc-mismatch"])


@pytest.mark.parametrize("system", ["custom_prefix", "unknown", "nixos", "fedora"])
def test_other_layouts_and_a_distribution_nobody_knows(tv, release_server, system):
    needs = {"libQt6Core.so.6": ["Qt_6.12"]}
    # NixOS has no loader at the usual place, so the released program cannot start there.
    give(release_server, made.program(needs))
    tv.on(system)
    tv.runs_on(system)
    said = glance(tv)
    assert said["from"] == ("build" if system == "nixos" else "prebuilt")


def test_a_system_that_cannot_be_read_takes_nothing_ready_made(tv, release_server):
    give(release_server, made.program())
    tv.on("neon", lambda tree: tree.file("/usr/bin/python3.12", ""))
    assert glance(tv)["from"] == "build"


@pytest.mark.parametrize("enforced", ["", "1"])
def test_a_program_that_does_not_fit_is_never_run(tv, release_server, enforced):
    """Whether BIGSCREEN_SUITE_ENFORCE is set makes no difference to it."""
    tv.ctx.system.environ["BIGSCREEN_SUITE_ENFORCE"] = enforced
    give(release_server, made.program(machine=ARM))
    glance(tv)
    ((_, args, _),) = tv.told
    assert "--from-source" in args


def test_a_check_that_goes_wrong_leaves_it_to_the_installer(tv, release_server, monkeypatch):
    """As before there was one: what cannot be judged is no reason not to install."""
    made.publish(release_server)

    def surprise(*about):
        raise RuntimeError("a library folder nobody thought of")

    monkeypatch.setattr("bigscreen_suite.programs.choose", surprise)
    assert glance(tv) == {}
    ((_, args, _),) = tv.told
    assert "--from-source" not in args
    assert "RuntimeError: a library folder nobody thought of" in tv.text


def test_what_only_the_suite_may_say_does_not_come_from_a_shell(tmp_path, release_server):
    stray = {"BIGSCREEN_ARTIFACT": "/tmp/any.tar.gz", "BIGSCREEN_SERVICE_BACKEND": "runit-user"}
    system = System({"PATH": "/usr/bin:/bin", "KEPT": "1", **stray})
    script, out = tmp_path / "x.sh", tmp_path / "out"
    script.write_text(f"env >{out}\n")
    assert system.script(script, []) == 0
    said = out.read_text()
    assert "KEPT=1" in said and not any(name in said for name in stray)
    assert system.script(script, [], {"BIGSCREEN_ARTIFACT": "/checked"}) == 0
    assert "BIGSCREEN_ARTIFACT=/checked" in out.read_text()
    ctx = Context.from_environment({"HOME": str(tmp_path), **stray})
    assert not set(stray) & set(ctx.system.environ)
