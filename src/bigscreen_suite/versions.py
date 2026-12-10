"""The tested set of releases, `versions.toml`: parse, validate, and rewrite one repository's pin."""

from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from importlib import resources

VERSION = re.compile(r"\d+\.\d+\.\d+")
SHA256 = re.compile(r"[0-9a-f]{64}")
ASSET = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
ENV_NAME = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
PLACEHOLDER = re.compile(r"\{([^{}]*)\}")
URL = re.compile(r"https://[A-Za-z0-9.-]+(:[0-9]{1,5})?(/[A-Za-z0-9._~/-]*)?")
COMMIT = re.compile(r"[0-9a-f]{40}")
REPOSITORY_KEYS = {"version", "entry", "args", "env", "owner", "files", "source", "signing_key"}
ENTRY_KEYS = {"asset", "sha256"}
LIBRARY_KEYS = {"url", "commit", "version", "minimum", "tested"}
MINIMUM_KEYS = {"qt", "kf"}
TESTED_KEYS = {"qt", "kf", "plasma_bigscreen", "architectures"}


def newer(one: str, other: str | None) -> bool:
    """Whether release `one` is newer than `other` ("1.2.3" or "v1.2.3"; None: nothing installed)."""
    if other is None:
        return True
    return _key(one) > _key(other)


def _key(version: str) -> tuple[int, ...]:
    """1.2.3 of "v1.2.3" or "1.2.3"; a checkout's "0.0.0.dev0" counts as 0.0.0."""
    match = re.match(r"v?(\d+)\.(\d+)\.(\d+)", version)
    return tuple(int(part) for part in match.groups()) if match else (0, 0, 0)


class VersionsError(ValueError):
    """`versions.toml` is not valid; the message lists every problem."""


@dataclass(frozen=True)
class Entry:
    """The release asset that installs a repository, with its expected SHA-256."""

    asset: str
    sha256: str


@dataclass(frozen=True)
class Repository:
    name: str
    version: str
    entry: Entry | None = None
    args: tuple[str, ...] = ()
    env: Mapping[str, str] = field(default_factory=dict)
    owner: str = ""  # whose releases these are, when not the organization's (Flimmer: upstream)
    files: Mapping[str, str] = field(default_factory=dict)  # more release assets: name -> SHA-256
    source: str = ""  # an https:// address it is installed from (Couchside: its .flatpakref)
    signing_key: str = ""  # SHA-256 of the signing key that address must carry

    @property
    def tag(self) -> str:
        return f"v{self.version}"

    def file(self, name: str) -> str:
        """An asset name of `files` ("{version}" filled in) for this release."""
        return name.format_map({"version": self.version})

    def pinned(self) -> dict[str, str]:
        """`files` with the version filled into the names: asset name -> SHA-256."""
        return {self.file(name): digest for name, digest in self.files.items()}

    def command(self) -> tuple[list[str], dict[str, str]]:
        """The entry script's arguments and extra environment, with `{version}` filled in."""
        fill = {"version": self.version}
        return [a.format_map(fill) for a in self.args], {k: v.format_map(fill) for k, v in self.env.items()}


@dataclass(frozen=True)
class Library:
    """A library some screens need at run time (`[libraries.<name>]`). The suite never builds,
    downloads or installs it: `doctor` and `install` look for it and say how to get it."""

    name: str
    url: str  # its upstream repository
    commit: str  # the one revision the whole suite is tested with
    version: str  # the version that revision reports
    qt: str  # the oldest Qt it builds and runs with
    kf: str  # the oldest KDE Frameworks it needs
    tested: Mapping[str, object] = field(default_factory=dict)  # qt, kf, plasma_bigscreen, architectures


@dataclass(frozen=True)
class VersionSet:
    organization: str
    repositories: Mapping[str, Repository]
    libraries: Mapping[str, Library] = field(default_factory=dict)

    def installable(self) -> list[Repository]:
        """The repositories the suite installs on the television, in the order of the file."""
        return [r for r in self.repositories.values() if r.entry is not None]


def _problems_of_strings(where: str, value: object, problems: list[str]) -> None:
    for text in value if isinstance(value, list) else [value]:
        for name in PLACEHOLDER.findall(text):
            if name != "version":
                problems.append(f"{where}: unknown placeholder {{{name}}}")


def _repository(name: str, table: object, problems: list[str]) -> Repository | None:
    if not isinstance(table, dict):
        problems.append(f"{name}: not a table")
        return None
    for key in sorted(set(table) - REPOSITORY_KEYS):
        problems.append(f"{name}: unknown key {key!r}")
    version = table.get("version")
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        problems.append(f"{name}: version must look like 1.2.3")
        version = "0.0.0"
    entry = None
    if "entry" in table:
        raw = table["entry"]
        if not isinstance(raw, dict) or set(raw) != ENTRY_KEYS:
            problems.append(f"{name}: entry needs exactly asset and sha256")
        elif not isinstance(raw["asset"], str) or not ASSET.fullmatch(raw["asset"]):
            problems.append(f"{name}: entry.asset is not a file name")
        elif not isinstance(raw["sha256"], str) or not SHA256.fullmatch(raw["sha256"]):
            problems.append(f"{name}: entry.sha256 must be 64 lower-case hex digits")
        else:
            entry = Entry(raw["asset"], raw["sha256"])
    args = table.get("args", [])
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        problems.append(f"{name}: args must be a list of strings")
        args = []
    _problems_of_strings(f"{name}.args", args, problems)
    env = table.get("env", {})
    if not isinstance(env, dict) or not all(
        isinstance(v, str) and ENV_NAME.fullmatch(k) for k, v in env.items()
    ):
        problems.append(f"{name}: env must map NAME to a string")
        env = {}
    for key, value in env.items():
        _problems_of_strings(f"{name}.env.{key}", value, problems)
    if ("args" in table or "env" in table) and "entry" not in table:
        problems.append(f"{name}: args and env need an entry")
    owner = table.get("owner", "")
    if not isinstance(owner, str) or (owner and not ASSET.fullmatch(owner)):
        problems.append(f"{name}: owner is not a GitHub account name")
        owner = ""
    files = table.get("files", {})
    if not isinstance(files, dict) or not all(
        isinstance(digest, str)
        and SHA256.fullmatch(digest)
        and ASSET.fullmatch(asset.replace("{version}", "1"))
        for asset, digest in files.items()
    ):
        problems.append(f"{name}: files must map asset names to 64 lower-case hex digits")
        files = {}
    source = table.get("source", "")
    if not isinstance(source, str) or (source and not URL.fullmatch(source)):
        problems.append(f"{name}: source must be an https:// address")
        source = ""
    key = table.get("signing_key", "")
    if not isinstance(key, str) or (key and not SHA256.fullmatch(key)):
        problems.append(f"{name}: signing_key must be 64 lower-case hex digits")
        key = ""
    if bool(source) != bool(key):
        problems.append(f"{name}: source and signing_key go together")
    return Repository(name, version, entry, tuple(args), dict(env), owner, dict(files), source, key)


def _versions(where: str, value: object, keys: set[str], problems: list[str]) -> dict:
    """An inline table of the keys `keys`, each a version like 1.2.3 (`architectures`: names)."""
    if not isinstance(value, dict) or set(value) != keys:
        problems.append(f"{where} needs exactly {', '.join(sorted(keys))}")
        return {}
    for key, item in value.items():
        if key == "architectures":
            if not isinstance(item, list) or not item or not all(isinstance(a, str) for a in item):
                problems.append(f"{where}.architectures must be a list of names")
        elif not isinstance(item, str) or not VERSION.fullmatch(item):
            problems.append(f"{where}.{key} must look like 1.2.3")
    return dict(value)


def _library(name: str, table: object, problems: list[str]) -> Library | None:
    where = f"libraries.{name}"
    if not isinstance(table, dict):
        problems.append(f"{where}: not a table")
        return None
    for key in sorted(set(table) - LIBRARY_KEYS):
        problems.append(f"{where}: unknown key {key!r}")
    for key in sorted(LIBRARY_KEYS - set(table)):
        problems.append(f"{where}: {key} is missing")
    url, commit, version = table.get("url"), table.get("commit"), table.get("version")
    if "url" in table and not (isinstance(url, str) and URL.fullmatch(url)):
        problems.append(f"{where}: url must be an https:// address")
    if "commit" in table and not (isinstance(commit, str) and COMMIT.fullmatch(commit)):
        problems.append(f"{where}: commit must be 40 lower-case hex digits")
    if "version" in table and not (isinstance(version, str) and VERSION.fullmatch(version)):
        problems.append(f"{where}: version must look like 1.2.3")
    minimum = _versions(f"{where}.minimum", table.get("minimum"), MINIMUM_KEYS, problems)
    tested = _versions(f"{where}.tested", table.get("tested"), TESTED_KEYS, problems)
    if not minimum or not tested:
        return None
    return Library(name, str(url), str(commit), str(version), minimum["qt"], minimum["kf"], tested)


def load(text: str) -> VersionSet:
    """Parse `versions.toml`; raises VersionsError naming every problem, not only the first."""
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise VersionsError(f"versions.toml: {error}") from None
    problems: list[str] = []
    if data.get("schema") != 1:
        problems.append("schema must be 1")
    organization = data.get("organization")
    if not isinstance(organization, str) or not ASSET.fullmatch(organization):
        problems.append("organization is missing")
    tables = data.get("repositories")
    repositories: dict[str, Repository] = {}
    if not isinstance(tables, dict) or not tables:
        problems.append("no [repositories.<name>] tables")
    else:
        for name, table in tables.items():
            if not ASSET.fullmatch(name):
                problems.append(f"{name!r} is not a repository name")
                continue
            repository = _repository(name, table, problems)
            if repository is not None:
                repositories[name] = repository
    # Optional: a versions.toml without it (any written before it existed) still loads. Other
    # top-level tables are ignored, as releases before this one ignore this one.
    found = data.get("libraries", {})
    libraries: dict[str, Library] = {}
    if not isinstance(found, dict):
        problems.append("libraries must be [libraries.<name>] tables")
    else:
        for name, table in found.items():
            if not ASSET.fullmatch(name):
                problems.append(f"{name!r} is not a library name")
                continue
            library = _library(name, table, problems)
            if library is not None:
                libraries[name] = library
    if problems:
        raise VersionsError("versions.toml: " + "; ".join(problems))
    return VersionSet(str(organization), repositories, libraries)


def packaged(files=None) -> VersionSet:
    """The set inside this package (copied in when the release is built)."""
    root = files if files is not None else resources.files(__package__)
    return load((root / "data" / "versions.toml").read_text(encoding="utf-8"))


def rewrite(
    text: str,
    name: str,
    version: str,
    sha256: str | None,
    files: Mapping[str, str] | None = None,
    signing_key: str | None = None,
) -> str:
    """`text` with the `version` (and the entry's `sha256`, the `files` checksums and the
    `signing_key`) of one repository replaced.

    Line-based, so comments and layout stay; `files` is one line. Raises VersionsError when the
    table is missing or the result does not load.
    """
    digests = [sha256, signing_key, *(files or {}).values()]
    if not VERSION.fullmatch(version) or not all(d is None or SHA256.fullmatch(d) for d in digests):
        raise VersionsError(f"{name}: not a version and checksums: {version} {digests}")
    lines = text.splitlines(keepends=True)
    header = f"[repositories.{name}]"
    inside = found = False
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("["):
            inside = stripped == header
            found = found or inside
        elif inside and stripped.startswith("version"):
            lines[index] = re.sub(r'"[^"]*"', f'"{version}"', line, count=1)
        elif inside and sha256 is not None and stripped.startswith("entry"):
            lines[index] = re.sub(r'sha256 = "[^"]*"', f'sha256 = "{sha256}"', line, count=1)
        elif inside and files is not None and stripped.startswith("files"):
            pairs = ", ".join(f'"{asset}" = "{digest}"' for asset, digest in files.items())
            lines[index] = f"files = {{ {pairs} }}\n"
        elif inside and signing_key is not None and stripped.startswith("signing_key"):
            lines[index] = f'signing_key = "{signing_key}"\n'
    if not found:
        raise VersionsError(f"versions.toml has no {header}")
    result = "".join(lines)
    changed = load(result).repositories[name]
    if (
        changed.version != version
        or (sha256 is not None and (changed.entry is None or changed.entry.sha256 != sha256))
        or (files is not None and dict(changed.files) != dict(files))
        or (signing_key is not None and changed.signing_key != signing_key)
    ):
        raise VersionsError(f"{header} could not be rewritten")
    return result
