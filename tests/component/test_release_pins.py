"""Checksum availability when the tested-set workflow proposes a new asset pin."""

import hashlib
import runpy
from pathlib import Path

import pytest

from bigscreen_suite import fetch, versions


@pytest.mark.parametrize("status", [200, 404, 503])
def test_pinning_an_asset_checks_the_manifest_when_available(status, monkeypatch, release_server):
    script = Path(__file__).resolve().parents[2] / "packaging/versions.py"
    assets = runpy.run_path(str(script))["assets"]
    repository = versions.Repository("example", "1.0.0", files={"bundle": ""})
    release_server.publish(repository.name, repository.tag, {"bundle": b"release"}, sums=status == 200)
    original_answer = release_server.answer

    def answer(path):
        if status == 503 and path.endswith("/SHA256SUMS"):
            return 503, {}, b"temporarily unavailable"
        return original_answer(path)

    monkeypatch.setattr(release_server, "answer", answer)
    fetcher = fetch.Fetcher(release_server.client_context())
    args = fetcher, release_server.releases_of(repository.name), repository.version, repository
    start = len(release_server.requests)
    if status == 503:
        with pytest.raises(fetch.FetchError):
            assets(*args)
        assert not any(path.endswith("/bundle") for path in release_server.requests[start:])
    else:
        assert assets(*args) == {"bundle": hashlib.sha256(b"release").hexdigest()}
