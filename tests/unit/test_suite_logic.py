"""The installer's pure parts: the tested set, version order, paths, choices and checksums."""

from pathlib import Path

import pytest

from bigscreen_suite import fetch, versions
from bigscreen_suite.apps import APPS
from bigscreen_suite.components import BY_KEY, COMPONENTS, UsageError
from bigscreen_suite.paths import Paths
from bigscreen_suite.selection import choose
from bigscreen_suite.system import Unit

ROOT = Path(__file__).resolve().parents[2]
HASH = "a" * 64
A = 'schema = 1\norganization = "O"\n[repositories.a]\nversion = "1.0.0"\n'
GOOD = f"""
schema = 1
organization = "Org"

[repositories.one]
version = "1.2.3"   # kept
entry = {{ asset = "get.sh", sha256 = "{HASH}" }}
args = ["--version", "{{version}}"]
env = {{ ONE_VERSION = "v{{version}}" }}

[repositories.two]
version = "0.1.0"
"""


def test_the_tested_set_loads():
    found = versions.load(GOOD)
    one = found.repositories["one"]
    assert found.organization == "Org"
    assert one.tag == "v1.2.3"
    assert one.command() == (["--version", "1.2.3"], {"ONE_VERSION": "v1.2.3"})
    assert [r.name for r in found.installable()] == ["one"]


def test_the_repositorys_own_set_is_complete():
    found = versions.load((ROOT / "versions.toml").read_text())
    # Every component and VacuumTube have a checked installer.
    assert [r.name for r in found.installable()] == [*(c.repo for c in COMPONENTS), "VacuumTube"]
    assert {"bigscreen-remote", "ha-bigscreen-bridge"} <= set(found.repositories)
    # Every application but Flimmer, which has no upstream release to pin.
    assert {a.repo for a in APPS} - set(found.repositories) == {"flimmer"}
    assert set(found.repositories["stremio-tv"].pinned()) == {
        "stremio-tv-x86_64.flatpak",
        "stremio-tv-aarch64.flatpak",
    }
    assert versions.packaged().repositories == found.repositories


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("schema = [", "versions.toml: "),
        ('schema = 2\norganization = "O"\n[repositories.a]\nversion = "1.0.0"', "schema must be 1"),
        ("schema = 1\n[repositories.a]\nversion = '1.0.0'", "organization is missing"),
        ('schema = 1\norganization = "O"', "no [repositories.<name>] tables"),
        ('schema = 1\norganization = "O"\n[repositories]\n"a b" = {}', "'a b' is not a repository name"),
        ('schema = 1\norganization = "O"\n[repositories]\na = 1', "a: not a table"),
        ('schema = 1\norganization = "O"\n[repositories.a]\nversion = "1"\nx = 1', "unknown key 'x'"),
        ('schema = 1\norganization = "O"\n[repositories.a]\nversion = "1"', "version must look like 1.2.3"),
        (
            A + 'entry = {asset = "g"}',
            "exactly asset and sha256",
        ),
        (
            A + f'entry = {{asset = "../g", sha256 = "{HASH}"}}',
            "entry.asset is not a file name",
        ),
        (
            A + 'entry = {asset = "g", sha256 = "A"}',
            "64 lower-case hex",
        ),
        (
            A + 'args = "x"',
            "args must be a list of strings",
        ),
        (
            A + 'args = ["{home}"]',
            "unknown placeholder {home}",
        ),
        (
            A + 'env = {lower = "x"}',
            "env must map NAME to a string",
        ),
        (
            A + 'env = {A = "{x}"}',
            "a.env.A: unknown placeholder {x}",
        ),
        (
            A + "args = []",
            "args and env need an entry",
        ),
        (A + 'owner = "a/b"', "owner is not a GitHub account name"),
        (A + f'files = {{ "../x" = "{HASH}" }}', "files must map asset names"),
        (A + 'files = { "x" = "y" }', "files must map asset names"),
        (A + f'files = {{ "x-{{arch}}" = "{HASH}" }}', "files must map asset names"),
        (A + f'source = "http://x/y"\nsigning_key = "{HASH}"', "source must be an https:// address"),
        (A + 'source = "https://x/y"\nsigning_key = "B"', "signing_key must be 64 lower-case hex"),
        (A + 'source = "https://x/y"', "source and signing_key go together"),
    ],
)
def test_every_problem_is_named(text, problem):
    with pytest.raises(versions.VersionsError) as raised:
        versions.load(text)
    assert problem in str(raised.value)


PIN = "ef7d939b8de6485ae2a64a7bce21182cd7991df6"
LIBRARY = f"""
[libraries.bigscreen-ui]
url = "https://invent.kde.org/libraries/bigscreen-ui.git"
commit = "{PIN}"
version = "0.1.0"
minimum = {{ qt = "6.11.0", kf = "6.14.0" }}
tested = {{ qt = "6.12.0", kf = "6.32.0", plasma_bigscreen = "6.8.4", architectures = ["x86_64"] }}
"""


def test_the_suites_one_pin_of_kde_bigscreen_ui():
    for found in (versions.load((ROOT / "versions.toml").read_text()), versions.packaged()):
        pin = found.libraries["bigscreen-ui"]
        assert (pin.url, pin.commit, pin.version) == (
            "https://invent.kde.org/libraries/bigscreen-ui.git",
            PIN,
            "0.1.0",
        )
        assert (pin.qt, pin.kf) == ("6.11.0", "6.14.0")
        assert pin.tested == {
            "qt": "6.12.0",
            "kf": "6.32.0",
            "plasma_bigscreen": "6.8.4",
            "architectures": ["x86_64"],
        }
        # A library is not something the suite installs a release of.
        assert "bigscreen-ui" not in found.repositories
    assert versions.load(GOOD + LIBRARY).libraries["bigscreen-ui"].commit == PIN


def test_a_versions_toml_without_libraries_or_with_unknown_tables_loads():
    # Every versions.toml written before the table existed; and the way this release reads one
    # with tables added later (as releases before this one read the libraries table).
    assert versions.load(GOOD).libraries == {}
    later = versions.load(GOOD + LIBRARY + '\n[later.thing]\nkey = "value"\n')
    assert set(later.libraries) == {"bigscreen-ui"}
    assert set(later.repositories) == {"one", "two"}


def test_libraries_must_be_tables():
    with pytest.raises(versions.VersionsError, match=r"libraries must be \[libraries.<name>\] tables"):
        versions.load("libraries = 1\n" + GOOD)


def test_moving_a_repository_keeps_the_library_pin():
    text = versions.rewrite(GOOD + LIBRARY, "two", "0.2.0", None)
    assert LIBRARY in text
    assert versions.load(text).libraries["bigscreen-ui"].commit == PIN


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (
            ("[libraries.bigscreen-ui]", "[libraries]\nbigscreen-ui = 1\n[x]"),
            "libraries.bigscreen-ui: not a table",
        ),
        (("[libraries.bigscreen-ui]", "[libraries.'a b']"), "'a b' is not a library name"),
        (('version = "0.1.0"', 'version = "0.1.0"\nextra = 1'), "bigscreen-ui: unknown key 'extra'"),
        (('version = "0.1.0"', ""), "libraries.bigscreen-ui: version is missing"),
        (("https://invent", "http://invent"), "url must be an https:// address"),
        ((PIN, PIN[:7]), "commit must be 40 lower-case hex digits"),
        (('version = "0.1.0"', 'version = "0.1"'), "libraries.bigscreen-ui: version must look like 1.2.3"),
        ((', kf = "6.14.0"', ""), "minimum needs exactly kf, qt"),
        (('qt = "6.11.0"', 'qt = "6.11"'), "libraries.bigscreen-ui.minimum.qt must look like 1.2.3"),
        (('["x86_64"]', "[]"), "tested.architectures must be a list of names"),
        (('["x86_64"]', '"x86_64"'), "tested.architectures must be a list of names"),
        (("tested = {", "tested = 1\nx = {"), "tested needs exactly architectures, kf, plasma_bigscreen, qt"),
    ],
)
def test_every_library_problem_is_named(change, problem):
    old, new = change
    text = GOOD + LIBRARY.replace(old, new, 1)
    assert text != GOOD + LIBRARY
    with pytest.raises(versions.VersionsError) as raised:
        versions.load(text)
    assert problem in str(raised.value)


def test_rewrite_changes_one_table_and_keeps_comments():
    text = versions.rewrite(GOOD, "one", "1.3.0", "b" * 64)
    assert 'version = "1.3.0"   # kept' in text
    assert f'sha256 = "{"b" * 64}"' in text
    assert versions.load(text).repositories["two"].version == "0.1.0"
    assert 'version = "0.2.0"' in versions.rewrite(GOOD, "two", "0.2.0", None)


APPLICATIONS = f"""
schema = 1
organization = "Org"

[repositories.bundle]
version = "1.0.0"
owner = "upstream"
files = {{ "b-{{version}}-x86_64.flatpak" = "{HASH}" }}

[repositories.ref]
version = "1.0.0"
source = "https://example.org:8443/ref/app.flatpakref"
signing_key = "{HASH}"
"""


def test_applications_pin_files_owners_and_signing_keys():
    found = versions.load(APPLICATIONS).repositories
    assert found["bundle"].owner == "upstream"
    assert found["bundle"].pinned() == {"b-1.0.0-x86_64.flatpak": HASH}
    assert found["ref"].source == "https://example.org:8443/ref/app.flatpakref"
    text = versions.rewrite(APPLICATIONS, "bundle", "1.1.0", None, {"b-{version}-x86_64.flatpak": "c" * 64})
    assert versions.load(text).repositories["bundle"].pinned() == {"b-1.1.0-x86_64.flatpak": "c" * 64}
    text = versions.rewrite(APPLICATIONS, "ref", "1.1.0", None, None, "d" * 64)
    assert versions.load(text).repositories["ref"].signing_key == "d" * 64
    with pytest.raises(versions.VersionsError, match="could not be rewritten"):
        versions.rewrite(APPLICATIONS, "ref", "1.1.0", None, {"x": "c" * 64})
    with pytest.raises(versions.VersionsError, match="could not be rewritten"):
        versions.rewrite(APPLICATIONS, "bundle", "1.1.0", None, None, "d" * 64)
    with pytest.raises(versions.VersionsError, match="not a version and checksums"):
        versions.rewrite(APPLICATIONS, "bundle", "1.1.0", None, {"x": "no"})


@pytest.mark.parametrize(
    ("name", "version", "digest", "problem"),
    [
        ("one", "1.3", None, "not a version and checksum"),
        ("one", "1.3.0", "x", "not a version and checksum"),
        ("three", "1.3.0", None, "has no [repositories.three]"),
        ("two", "1.3.0", HASH, "could not be rewritten"),
    ],
)
def test_rewrite_refuses(name, version, digest, problem):
    with pytest.raises(versions.VersionsError, match=problem.replace("[", r"\[")):
        versions.rewrite(GOOD, name, version, digest)


def test_version_order():
    assert versions.newer("1.10.0", "1.9.9")
    assert versions.newer("v2.0.0", "1.99.99")
    assert not versions.newer("1.0.0", "v1.0.0")
    assert versions.newer("0.0.1", None)
    assert versions.newer("0.0.1", "0.0.0.dev0")
    assert not versions.newer("unknown", "0.0.0")


def test_paths_follow_xdg_and_ignore_relative_values():
    paths = Paths.from_environment({"HOME": "/h", "XDG_DATA_HOME": "/d", "XDG_CONFIG_HOME": "rel"})
    assert paths.data == Path("/d")
    assert paths.config == Path("/h/.config")
    assert paths.units == Path("/h/.config/systemd/user")
    assert paths.program == Path("/d/bigscreen-suite/current/bigscreen-suite.pyz")
    assert paths.launcher == Path("/h/.local/bin/bigscreen-suite")
    assert BY_KEY["bridge"].data(paths) == Path("/h/.local/share/bigscreen-bridge")
    assert BY_KEY["glance"].config(paths) == Path("/h/.config/plasma-glance")


def keys(chosen):
    return [c.key for c in chosen.components], [a.key for a in chosen.apps]


def test_choosing_components_and_applications():
    core = [c.key for c in COMPONENTS]
    assert core == ["bridge", "remote", "glance", "ambient", "assist"]
    assert keys(choose()) == (core, [])
    assert keys(choose("assist, plasma-glance,glance")) == (["glance", "assist"], [])
    assert keys(choose("bigscreen-remote")) == (["remote"], [])
    assert keys(choose(apps="flimmer,stremio-tv")) == (core, ["stremio-tv", "flimmer"])
    assert keys(choose(everything=True)) == (core, ["stremio-tv", "couchside", "vacuumtube", "flimmer"])
    # --only is exact, and may name applications; --apps adds to it.
    assert keys(choose("couchside")) == ([], ["couchside"])
    assert keys(choose("bridge,VacuumTube", "couchside")) == (["bridge"], ["couchside", "vacuumtube"])
    assert keys(choose("glance", everything=True)) == (["glance"], [a.key for a in APPS])
    with pytest.raises(UsageError, match="unknown component or application 'tv'"):
        choose("tv")
    with pytest.raises(UsageError, match="glance is not an application"):
        choose(apps="glance")


def test_components_name_their_units_and_install_lines():
    glance = BY_KEY["glance"]
    assert (glance.service, glance.timer, glance.updater) == (
        "plasma-glance.service",
        "plasma-glance-update.timer",
        "plasma-glance-update.service",
    )
    assert BY_KEY["bridge"].one_line("O") == (
        "curl -fsSL https://github.com/O/bigscreen-bridge/releases/latest/download/install.sh | sh"
    )


def test_unit_states():
    assert Unit("loaded", "active", "enabled").enabled
    assert not Unit("loaded", "active", "disabled").enabled
    assert Unit("not-found", "inactive", "").missing


def test_sums_and_the_github_address():
    text = f"{HASH}  a.whl\n{'B' * 64} *b.tar.gz\nnot a line\n"
    assert fetch.parse_sums(text) == {"a.whl": HASH, "b.tar.gz": "b" * 64}
    assert fetch.github({}) == "https://github.com"
    assert fetch.github({"BIGSCREEN_SUITE_GITHUB": "https://mirror.example/"}) == "https://mirror.example"
    with pytest.raises(fetch.FetchError, match="https://"):
        fetch.github({"BIGSCREEN_SUITE_GITHUB": "http://mirror.example"})


def test_library_folders_default_to_both_architectures_and_can_be_stood_in_for():
    from bigscreen_suite.context import LIBDIRS, Context

    assert {"/usr/lib/x86_64-linux-gnu", "/usr/lib/aarch64-linux-gnu"} <= set(LIBDIRS)
    assert Context.from_environment({"HOME": "/h"}).libdirs == LIBDIRS
    stood_in = Context.from_environment({"HOME": "/h", "BIGSCREEN_SUITE_LIBDIRS": "/a::/b"})
    assert stood_in.libdirs == ("/a", "/b")
