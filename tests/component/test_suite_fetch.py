"""Downloads: verified HTTPS only, the latest-release redirect, and SHA256SUMS checks."""

import ssl

import pytest

from bigscreen_suite import fetch
from bigscreen_suite.system import System

REPO = "fetch-test"


@pytest.fixture
def fetcher(release_server):
    return fetch.Fetcher(release_server.client_context(), timeout=10)


def test_latest_tag_follows_the_redirect(release_server, fetcher):
    release_server.publish(REPO, "v2.3.4", {"a.txt": b"a"})
    assert fetcher.latest_tag(release_server.releases_of(REPO)) == "v2.3.4"


def test_latest_tag_needs_a_release(release_server, fetcher):
    with pytest.raises(fetch.FetchError, match="cannot download"):
        fetcher.latest_tag(release_server.releases_of("no-such-repo"))
    release_server.redirects[f"/x/{REPO}/releases/latest"] = "/x/elsewhere"
    release_server.pages["/x/elsewhere"] = b"not a release"
    with pytest.raises(fetch.FetchError, match="does not lead to a release"):
        fetcher.latest_tag(f"{release_server.url}/x/{REPO}/releases")


def test_redirects_away_from_https_are_refused(release_server, fetcher):
    release_server.redirects["/down/latest"] = "http://127.0.0.1:9/plain"
    with pytest.raises(fetch.FetchError, match="refused a redirect away from https"):
        fetcher.latest_tag(f"{release_server.url}/down")
    with pytest.raises(fetch.FetchError, match="not an https:// address"):
        fetcher.latest_tag("http://127.0.0.1:9/releases")


def test_a_server_the_system_does_not_trust_is_refused(release_server):
    # The default context: the test CA is not among the system's, so TLS fails; nothing is relaxed.
    with pytest.raises(fetch.FetchError, match=r"(?i)certificate.verify.failed"):
        fetch.Fetcher(ssl.create_default_context(), timeout=10).latest_tag(release_server.releases_of(REPO))


def test_verified_downloads(tmp_path, release_server, fetcher):
    release_server.publish(REPO, "v1.0.0", {"a.txt": b"alpha", "b.txt": b"beta"})
    files = fetcher.verified(release_server.releases_of(REPO), "v1.0.0", ["a.txt"], tmp_path / "d")
    assert files["a.txt"].read_bytes() == b"alpha"
    with pytest.raises(fetch.IntegrityError, match=r"c\.txt is not listed"):
        fetcher.verified(release_server.releases_of(REPO), "v1.0.0", ["c.txt"], tmp_path / "d")
    with pytest.raises(fetch.IntegrityError, match="does not match"):
        fetcher.verified(
            release_server.releases_of(REPO), "v1.0.0", ["b.txt"], tmp_path / "d", {"b.txt": "0" * 64}
        )
    assert not (tmp_path / "d/b.txt").exists()


def test_downloads_have_a_size_limit_and_leave_nothing_behind(tmp_path, release_server, fetcher, monkeypatch):
    release_server.publish(REPO, "v1.0.1", {"big.bin": b"x" * 100})
    monkeypatch.setattr(fetch, "LIMIT", 10)
    url = f"{release_server.releases_of(REPO)}/download/v1.0.1/big.bin"
    with pytest.raises(fetch.FetchError, match="larger than 10 bytes"):
        fetcher.download(url, tmp_path / "big.bin")
    assert list(tmp_path.iterdir()) == []
    with pytest.raises(fetch.FetchError, match="cannot download"):
        fetcher.download(url, tmp_path / "missing-folder" / "big.bin")


@pytest.mark.parametrize("headers", [{"Content-Length": "30"}, {"Transfer-Encoding": "chunked"}])
def test_interrupted_download_preserves_destination(tmp_path, release_server, fetcher, monkeypatch, headers):
    dest = tmp_path / "bundle"
    dest.write_bytes(b"previous release")
    # The server closes before the promised body or final HTTP chunk arrives.
    monkeypatch.setattr(release_server, "answer", lambda path: (200, headers, b"3\r\nabc\r\n"))
    with pytest.raises(fetch.FetchError):
        fetcher.download(f"{release_server.url}/bundle", dest)
    assert dest.read_bytes() == b"previous release"
    assert not (tmp_path / "bundle.part").exists()


def test_system_reports_programs_that_cannot_run(tmp_path):
    system = System({"PATH": str(tmp_path)})
    assert system.systemctl("daemon-reload") == 127
    assert system.unit("x.service").load == "unknown"
    assert system.output(["busctl"]) is None
    assert system.bridge_status() is None
