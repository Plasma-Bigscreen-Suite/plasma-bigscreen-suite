"""Release archives of the components with compiled programs, laid out as the real ones, holding
minimal ELF files (tests.fixtures.platforms.elf) or a program that leaves a mark when it is run."""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
from collections.abc import Mapping

from tests.fixtures.platforms import GLIBC, elf

PROGRAMS = {
    "plasma-glance": ("plasma-glance", "plasma-glance-service"),
    "plasma-ambient": ("plasma-ambient", "plasma-ambient-service"),
    "plasma-assist": ("plasma-assist-overlay", "plasma-assist-settings"),
}
# What the releases for the television need from it.
NEEDS = {"libc.so.6": ["GLIBC_2.2.5", "GLIBC_2.39"], "libQt6Core.so.6": ["Qt_6", "Qt_6.12"]}


def program(needs: Mapping[str, list[str]] | None = None, **about) -> bytes:
    needs = NEEDS if needs is None else needs
    return elf(**{"interpreter": GLIBC, "needed": list(needs), "requires": needs, **about})


def pack(files: Mapping[str, bytes | str]) -> bytes:
    """A .tar.gz of these files, the same bytes every time; text is where a link leads."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz", compresslevel=1) as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            if isinstance(data, str):
                info.type, info.linkname = tarfile.SYMTYPE, data
                tar.addfile(info)
                continue
            info.size, info.mode = len(data), 0o755 if "/bin/" in f"/{name}" else 0o644
            tar.addfile(info, io.BytesIO(data))
    data = bytearray(out.getvalue())
    data[4:8] = bytes(4)  # gzip's time stamp
    return bytes(data)


def archive(repo: str, version: str, data: bytes | None = None) -> bytes:
    """`<repo>-<version>-x86_64.tar.gz`: Assist's has no top folder, the others' have one."""
    top = "" if repo == "plasma-assist" else f"{repo}-{version}/"
    return pack({f"{top}bin/{name}": program() if data is None else data for name in PROGRAMS[repo]})


def publish(server, version: str = "1.0.0", data: bytes | None = None, repos=tuple(PROGRAMS)) -> None:
    """Add the archives to releases that `publish_components` made."""
    for repo in repos:
        add(server, repo, version, {f"{repo}-{version}-x86_64.tar.gz": archive(repo, version, data)})


def add(server, repo: str, version: str, files: Mapping[str, bytes]) -> None:
    """More assets of a published release, listed in its SHA256SUMS."""
    release = server.releases[repo][f"v{version}"]
    before = {name: data for name, data in release.items() if name != "SHA256SUMS"}
    server.publish(repo, f"v{version}", {**before, **files})


def manifest(repo: str, version: str, entries: list[dict]) -> bytes:
    return json.dumps(
        {"schema": 1, "component": repo, "version": version, "artifacts": entries}, indent=1
    ).encode()


def entry(asset: str, data: bytes, **about) -> dict:
    """One build in artifacts.json; `about` replaces what it says."""
    said = {
        "asset": asset,
        "sha256": hashlib.sha256(data).hexdigest(),
        "target": {
            "machine": "x86_64",
            "bits": 64,
            "endianness": "little",
            "libc": {"kind": "glibc", "min": "2.39"},
            "cpu_level": "x86-64-v1",
        },
        "loader": GLIBC,
        "needs": [{"soname": name, "versions": versions} for name, versions in NEEDS.items()],
        "qt": {"min": "6.8.0", "private_api": False, "plugins": []},
    }
    return {**said, **about}
