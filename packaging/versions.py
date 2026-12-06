"""Compare versions.toml with the latest releases, and rewrite it to a new set (used by CI).

    python packaging/versions.py latest              print "name=vX.Y.Z ..." for every repository
                                                     whose latest release is newer than its pin
    python packaging/versions.py write name=vX.Y.Z   rewrite those pins in versions.toml; for an
                                                     installed component, the entry's SHA-256 is
                                                     taken from the new release's SHA256SUMS

Needs only the network (the releases/latest redirect, no API token) and `src/` on sys.path.
"""

from __future__ import annotations

import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from bigscreen_suite import fetch, versions  # noqa: E402

FILE = ROOT / "versions.toml"
WORD = re.compile(r"(?P<name>[a-z0-9-]{1,64})=v(?P<version>\d+\.\d+\.\d+)")


def releases(organization: str, name: str) -> str:
    return f"{fetch.GITHUB}/{organization}/{name}/releases"


def latest(fetcher: fetch.Fetcher, tested: versions.VersionSet) -> list[str]:
    newer = []
    for name, repository in tested.repositories.items():
        tag = fetcher.latest_tag(releases(tested.organization, name))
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
        digest = None
        if repository.entry is not None:
            with tempfile.TemporaryDirectory() as folder:
                asset = repository.entry.asset
                tag = f"v{match['version']}"
                files = fetcher.verified(
                    releases(tested.organization, repository.name), tag, [asset], Path(folder)
                )
                digest = fetch.sha256(files[asset])
        text = versions.rewrite(text, repository.name, match["version"], digest)
    return text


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
