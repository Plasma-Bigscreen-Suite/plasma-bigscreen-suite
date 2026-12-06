"""Compare versions.toml with the latest releases, and rewrite it to a new set (used by CI).

    python packaging/versions.py latest              print "name=vX.Y.Z ..." for every repository
                                                     whose latest release is newer than its pin
    python packaging/versions.py write name=vX.Y.Z   rewrite those pins in versions.toml; for an
                                                     installed component, the entry's SHA-256 is
                                                     taken from the new release's SHA256SUMS; an
                                                     application's `files` from its SHA256SUMS too,
                                                     or (a release without one) from the downloads
                                                     themselves, and its `signing_key` from its
                                                     `source`. The pull request shows every change.

Needs only the network (the releases/latest redirect, no API token) and `src/` on sys.path.
"""

from __future__ import annotations

import base64
import hashlib
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from bigscreen_suite import fetch, versions  # noqa: E402

FILE = ROOT / "versions.toml"
WORD = re.compile(r"(?P<name>[A-Za-z0-9-]{1,64})=v(?P<version>\d+\.\d+\.\d+)")


def releases(organization: str, name: str) -> str:
    return f"{fetch.GITHUB}/{organization}/{name}/releases"


def latest(fetcher: fetch.Fetcher, tested: versions.VersionSet) -> list[str]:
    newer = []
    for name, repository in tested.repositories.items():
        tag = fetcher.latest_tag(releases(repository.owner or tested.organization, name))
        if versions.newer(tag, repository.version):
            newer.append(f"{name}={tag}")
    return newer


def write(fetcher: fetch.Fetcher, text: str, words: list[str]) -> str:
    tested = versions.load(text)
    for word in words:
        match = WORD.fullmatch(word)
        if match is None or match["name"] not in tested.repositories:
            raise SystemExit(f"not <repository>=vX.Y.Z of versions.toml: {word}")
        repository = tested.repositories[match["name"]]
        version = match["version"]
        where = releases(repository.owner or tested.organization, repository.name)
        digest = None
        if repository.entry is not None:
            with tempfile.TemporaryDirectory() as folder:
                asset = repository.entry.asset
                files = fetcher.verified(where, f"v{version}", [asset], Path(folder))
                digest = fetch.sha256(files[asset])
        files = assets(fetcher, where, version, repository) if repository.files else None
        key = signing_key(fetcher, repository.source) if repository.source else None
        text = versions.rewrite(text, repository.name, version, digest, files, key)
    return text


def assets(fetcher: fetch.Fetcher, where: str, version: str, repository: versions.Repository) -> dict:
    """The SHA-256 of each of `files` in release `version`: checked against its SHA256SUMS when
    the release has one, else taken from the download (the pull request is the review)."""
    names = {name: name.format_map({"version": version}) for name in repository.files}
    with tempfile.TemporaryDirectory() as folder:
        try:
            fetcher.download(f"{where}/download/v{version}/SHA256SUMS", Path(folder) / "SHA256SUMS")
        except fetch.FetchError:
            for asset in names.values():
                fetcher.download(f"{where}/download/v{version}/{asset}", Path(folder) / asset)
            found = {asset: Path(folder) / asset for asset in names.values()}
        else:
            found = fetcher.verified(where, f"v{version}", list(names.values()), Path(folder))
        return {name: fetch.sha256(found[asset]) for name, asset in names.items()}


def signing_key(fetcher: fetch.Fetcher, source: str) -> str:
    """The SHA-256 of the signing key the .flatpakref at `source` carries now."""
    with tempfile.TemporaryDirectory() as folder:
        ref = Path(folder) / "ref"
        fetcher.download(source, ref)
        found = re.search(r"(?m)^GPGKey=(\S+)$", ref.read_text(encoding="utf-8"))
    if found is None:
        raise SystemExit(f"{source} carries no signing key")
    return hashlib.sha256(base64.b64decode(found[1], validate=True)).hexdigest()


def main(argv: list[str]) -> int:
    fetcher = fetch.Fetcher()
    text = FILE.read_text(encoding="utf-8")
    if argv[:1] == ["latest"] and len(argv) == 1:
        print(" ".join(latest(fetcher, versions.load(text))))
        return 0
    if argv[:1] == ["write"] and len(argv) > 1:
        FILE.write_text(write(fetcher, text, argv[1:]), encoding="utf-8")
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
