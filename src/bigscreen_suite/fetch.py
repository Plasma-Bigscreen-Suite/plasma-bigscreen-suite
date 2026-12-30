"""Downloads over verified HTTPS only, the latest-release redirect, and SHA256SUMS checks.

TLS is never relaxed: certificates and host names are checked by the default context, and a
redirect to anything but https:// is refused. `BIGSCREEN_SUITE_GITHUB` replaces
https://github.com (a mirror, or a test server whose certificate the system trusts); it must be
https:// too.
"""

from __future__ import annotations

import hashlib
import http.client
import os
import re
import ssl
import urllib.error
import urllib.request
from collections.abc import Iterable, Mapping
from pathlib import Path

GITHUB = "https://github.com"
TAG = re.compile(r"v\d+\.\d+\.\d+")
LIMIT = 256 * 1024 * 1024
USER_AGENT = "bigscreen-suite"


class FetchError(Exception):
    """A download failed; nothing from it was used."""


class NotFound(FetchError):
    """The server returned HTTP 404."""


class IntegrityError(FetchError):
    """A download does not match its checksum, or is not listed in SHA256SUMS."""


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith("https://"):
            raise FetchError(f"refused a redirect away from https: {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def github(environ: Mapping[str, str]) -> str:
    base = environ.get("BIGSCREEN_SUITE_GITHUB", GITHUB).rstrip("/")
    if not base.startswith("https://"):
        raise FetchError("BIGSCREEN_SUITE_GITHUB must be an https:// address")
    return base


class Fetcher:
    """Opens https:// addresses with certificate checks; `context` is for tests that bring a CA."""

    def __init__(self, context: ssl.SSLContext | None = None, timeout: float = 60) -> None:
        self.context = context or ssl.create_default_context()
        self.timeout = timeout
        self._opener = urllib.request.build_opener(
            _HttpsOnly(), urllib.request.HTTPSHandler(context=self.context)
        )

    def _open(self, url: str):
        if not url.startswith("https://"):
            raise FetchError(f"not an https:// address: {url}")
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            return self._opener.open(request, timeout=self.timeout)
        except (urllib.error.URLError, OSError, ValueError) as error:
            kind = NotFound if isinstance(error, urllib.error.HTTPError) and error.code == 404 else FetchError
            raise kind(f"cannot download {url}: {getattr(error, 'reason', error)}") from None

    def latest_tag(self, releases: str) -> str:
        """The tag of the latest release, from where `<releases>/latest` redirects to."""
        with self._open(f"{releases}/latest") as response:
            final = response.geturl()
        tag = final.rstrip("/").rsplit("/", 1)[-1]
        if "/releases/tag/" not in final or not TAG.fullmatch(tag):
            raise FetchError(f"{releases}/latest does not lead to a release")
        return tag

    def download(self, url: str, dest: Path) -> None:
        """Write `url` to `dest` (through `dest.part`, renamed when complete)."""
        part = dest.with_name(dest.name + ".part")
        try:
            with self._open(url) as response, part.open("wb") as out:
                expected = response.length
                size = 0
                while chunk := response.read(1 << 16):
                    size += len(chunk)
                    if size > LIMIT:
                        raise FetchError(f"{url} is larger than {LIMIT} bytes")
                    out.write(chunk)
                if expected is not None and size != expected:
                    raise FetchError(f"incomplete download from {url}: expected {expected} bytes, got {size}")
            os.replace(part, dest)
        except FetchError:
            part.unlink(missing_ok=True)
            raise
        except (OSError, http.client.HTTPException) as error:
            part.unlink(missing_ok=True)
            raise FetchError(f"cannot download {url}: {error}") from None

    def pinned(self, url: str, dest: Path, digest: str) -> Path:
        """Download `url` to `dest` and check it against `digest`, a checksum recorded elsewhere
        (versions.toml). A mismatch raises IntegrityError and removes the download."""
        self.download(url, dest)
        if sha256(dest) != digest:
            dest.unlink()
            raise IntegrityError(f"{dest.name} does not match its pinned checksum; it was not used")
        return dest

    def listed(self, releases: str, tag: str, folder: Path) -> dict[str, str]:
        """What release `tag` lists in its SHA256SUMS: name -> hash."""
        folder.mkdir(parents=True, exist_ok=True)
        self.download(f"{releases}/download/{tag}/SHA256SUMS", folder / "SHA256SUMS")
        return parse_sums((folder / "SHA256SUMS").read_text(encoding="utf-8", errors="replace"))

    def verified(
        self,
        releases: str,
        tag: str,
        names: Iterable[str],
        folder: Path,
        pins: Mapping[str, str] | None = None,
    ) -> dict[str, Path]:
        """Download `names` of release `tag` into `folder` and check each against SHA256SUMS.

        A name missing from SHA256SUMS, a mismatch, or a mismatch with `pins` (expected hashes
        recorded elsewhere) raises IntegrityError and removes what was downloaded.
        """
        base = f"{releases}/download/{tag}"
        listed = self.listed(releases, tag, folder)
        files: dict[str, Path] = {}
        for name in names:
            if name not in listed:
                raise IntegrityError(f"{name} is not listed in the SHA256SUMS of {tag}")
            path = folder / name
            self.download(f"{base}/{name}", path)
            actual = sha256(path)
            expected = {listed[name], (pins or {}).get(name, listed[name])}
            if expected != {actual}:
                path.unlink()
                raise IntegrityError(f"{name} of {tag} does not match its checksum; it was not used")
            files[name] = path
        return files


def parse_sums(text: str) -> dict[str, str]:
    """`SHA256SUMS` lines (`<hex>  <name>` or `<hex> *<name>`) as name -> hash."""
    sums = {}
    for line in text.splitlines():
        match = re.fullmatch(r"([0-9a-fA-F]{64}) [ *](\S+)", line.strip())
        if match:
            sums[match[2]] = match[1].lower()
    return sums


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1 << 16):
            digest.update(chunk)
    return digest.hexdigest()
