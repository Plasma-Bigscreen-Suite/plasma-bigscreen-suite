"""Fake GitHub releases over local HTTPS, fake component installers, and a television's HOME.

`ReleaseServer` answers the three kinds of address the suite uses, under
`https://127.0.0.1:<port>/<organization>/<repo>/releases/`: `latest` (a redirect to
`tag/<tag>`), `tag/<tag>`, and `download/<tag>/<file>`. Its certificate is signed by a CA made
for the test run; clients trust that CA through SSL_CERT_FILE / CURL_CA_BUNDLE or an SSL context,
never by turning verification off.
"""

from __future__ import annotations

import hashlib
import os
import re
import ssl
import subprocess
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ORGANIZATION = "Plasma-Bigscreen-Suite"
HERE = Path(__file__).resolve().parent
STUBS = HERE / "bin"
SAFE_PATH = re.compile(r"/[A-Za-z0-9._/-]*")


def make_ca(folder: Path) -> tuple[Path, Path, Path]:
    """A CA and a certificate for 127.0.0.1 signed by it: (ca.pem, server.pem, server.key)."""
    folder.mkdir(parents=True, exist_ok=True)
    ca, ca_key = folder / "ca.pem", folder / "ca.key"
    cert, key, csr = folder / "server.pem", folder / "server.key", folder / "server.csr"
    extensions = folder / "server.ext"
    extensions.write_text(
        "subjectAltName=IP:127.0.0.1\nbasicConstraints=critical,CA:FALSE\n"
        "keyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n"
        "subjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid\n"
    )
    ec = ["-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes"]
    ca_extensions = [
        "-addext",
        "basicConstraints=critical,CA:TRUE",
        "-addext",
        "keyUsage=critical,keyCertSign",
    ]
    commands = [
        [
            "req",
            "-x509",
            *ec,
            "-keyout",
            ca_key,
            "-out",
            ca,
            "-days",
            "2",
            "-subj",
            "/CN=test CA",
            *ca_extensions,
        ],
        ["req", *ec, "-keyout", key, "-out", csr, "-subj", "/CN=127.0.0.1"],
        [
            "x509",
            "-req",
            "-in",
            csr,
            "-CA",
            ca,
            "-CAkey",
            ca_key,
            "-CAcreateserial",
            "-out",
            cert,
            "-days",
            "2",
            "-extfile",
            extensions,
        ],
    ]
    for argv in commands:
        subprocess.run(["openssl", *map(str, argv)], check=True, capture_output=True)
    return ca, cert, key


@dataclass
class ReleaseServer:
    """Releases per repository: {repo: {tag: {name: bytes}}}, and which tag is the latest."""

    folder: Path
    releases: dict[str, dict[str, dict[str, bytes]]] = field(default_factory=dict)
    latest: dict[str, str] = field(default_factory=dict)
    requests: list[str] = field(default_factory=list)
    redirects: dict[str, str] = field(default_factory=dict)
    pages: dict[str, bytes] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.ca, cert, key = make_ca(self.folder)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(cert, key)
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                server.requests.append(self.path)
                # Only plain path characters reach a header (a redirect's Location).
                if not SAFE_PATH.fullmatch(self.path):
                    status, headers, body = 404, {}, b"Not Found"
                else:
                    status, headers, body = server.answer(self.path)
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.socket = context.wrap_socket(self.httpd.socket, server_side=True)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self) -> str:
        return f"https://127.0.0.1:{self.httpd.server_address[1]}"

    def releases_of(self, repo: str) -> str:
        return f"{self.url}/{ORGANIZATION}/{repo}/releases"

    def client_context(self) -> ssl.SSLContext:
        return ssl.create_default_context(cafile=str(self.ca))

    def publish(self, repo: str, tag: str, files: dict[str, bytes], sums: bool = True, latest: bool = True):
        files = dict(files)
        if sums:
            files["SHA256SUMS"] = "".join(
                f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in files.items()
            ).encode()
        self.releases.setdefault(repo, {})[tag] = files
        if latest:
            self.latest[repo] = tag

    def answer(self, path: str) -> tuple[int, dict[str, str], bytes]:
        if path in self.redirects:
            return 302, {"Location": self.redirects[path]}, b""
        if path in self.pages:
            return 200, {}, self.pages[path]
        parts = path.strip("/").split("/")
        if len(parts) >= 4 and parts[0] == ORGANIZATION and parts[2] == "releases":
            repo, rest = parts[1], parts[3:]
            latest = self.latest.get(repo)
            if rest == ["latest"] and latest:
                return 302, {"Location": f"/{ORGANIZATION}/{repo}/releases/tag/{latest}"}, b""
            if len(rest) == 3 and rest[:2] == ["latest", "download"] and latest:
                # As on GitHub: releases/latest/download/<file> is that file of the latest release.
                return 302, {"Location": f"/{ORGANIZATION}/{repo}/releases/download/{latest}/{rest[2]}"}, b""
            if len(rest) == 2 and rest[0] == "tag" and rest[1] in self.releases.get(repo, {}):
                return 200, {}, b"release page"
            if len(rest) == 3 and rest[0] == "download":
                data = self.releases.get(repo, {}).get(rest[1], {}).get(rest[2])
                if data is not None:
                    return 200, {"Content-Type": "application/octet-stream"}, data
        return 404, {}, b"Not Found"

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


# A component's released installer, as far as the suite can see: it records how it was run, puts
# the release link, the units and the uninstaller where the real one does, and asks systemctl to
# enable the service and (unless --no-auto-update) the update timer.
INSTALLER = r"""#!/bin/sh
set -eu
repo=@REPO@
version=@VERSION@
echo "$repo $version args=$* pin=${@PIN@:-}" >>"$STUB_SYSTEMD/installs.log"
[ "${FAKE_FAIL:-}" != "$repo" ] || { echo "$repo: the fake installer fails as asked" >&2; exit 4; }
auto=1
for arg in "$@"; do
    [ "$arg" != --no-auto-update ] || auto=0
done
units=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user
data=${XDG_DATA_HOME:-$HOME/.local/share}/$repo
[ "$repo" != bigscreen-bridge ] || data=$HOME/.local/share/$repo
case " $* " in
    *" --uninstall "*)
        systemctl --user disable --now "$repo.service" "$repo-update.timer"
        rm -f "$units/$repo.service" "$units/$repo-update.service" "$units/$repo-update.timer"
        rm -rf "$data"
        exit 0
        ;;
esac
if [ "$repo" = bigscreen-bridge ]; then
    config=$HOME/.config/$repo
    mkdir -p "$data/venvs/$version-20261206000000-1" "$config"
    ln -sfn "$data/venvs/$version-20261206000000-1" "$data/venv"
    chmod 700 "$config"
    on=false
    [ $auto = 0 ] || on=true
    printf '{"token": "x", "update": {"auto": %s}}\n' "$on" >"$config/config.json"
    chmod 600 "$config/config.json"
else
    share=$data/releases/$version/share/$repo
    [ "$repo" != plasma-assist ] || share=$share/packaging
    mkdir -p "$share"
    cp "$0" "$share/install.sh"
    ln -sfn "$data/releases/$version" "$data/current"
fi
mkdir -p "$units"
for unit in "$repo.service" "$repo-update.service" "$repo-update.timer"; do
    echo "[Unit]" >"$units/$unit"
done
systemctl --user daemon-reload
systemctl --user enable --now "$repo.service"
if [ $auto = 1 ]; then
    systemctl --user enable --now "$repo-update.timer"
else
    systemctl --user disable --now "$repo-update.timer"
fi
"""

ENTRY = {
    "bigscreen-bridge": ("install.sh", 'args = ["--version", "{version}"]', "BIGSCREEN_PIN"),
    "plasma-glance": ("get.sh", 'env = { PLASMA_GLANCE_VERSION = "v{version}" }', "PLASMA_GLANCE_VERSION"),
    "plasma-ambient": ("get.sh", 'env = { PLASMA_AMBIENT_VERSION = "v{version}" }', "PLASMA_AMBIENT_VERSION"),
    "plasma-assist": ("get.sh", 'env = { PLASMA_ASSIST_VERSION = "v{version}" }', "PLASMA_ASSIST_VERSION"),
}


def installer(repo: str, version: str) -> bytes:
    pin = ENTRY[repo][2]
    text = INSTALLER.replace("@REPO@", repo).replace("@VERSION@", version).replace("@PIN@", pin)
    return text.encode()


def publish_components(server: ReleaseServer, version: str = "1.0.0") -> str:
    """Publish every component at `version`; returns the versions.toml that pins them."""
    lines = ["schema = 1", f'organization = "{ORGANIZATION}"', ""]
    for repo, (asset, run, _) in ENTRY.items():
        data = installer(repo, version)
        server.publish(repo, f"v{version}", {asset: data})
        digest = hashlib.sha256(data).hexdigest()
        lines += [f"[repositories.{repo}]", f'version = "{version}"']
        lines += [f'entry = {{ asset = "{asset}", sha256 = "{digest}" }}', run, ""]
    lines += ["[repositories.bigscreen-remote]", 'version = "0.5.0"', ""]
    lines += ["[repositories.ha-bigscreen-bridge]", 'version = "0.7.0"', ""]
    return "\n".join(lines)


def television(root: Path, server: ReleaseServer | None = None) -> dict[str, str]:
    """The environment of a television whose HOME, XDG folders and systemd are all private."""
    home = root / "home"
    home.mkdir(parents=True, exist_ok=True)
    env = {
        "HOME": str(home),
        "XDG_DATA_HOME": str(home / ".local/share"),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_STATE_HOME": str(home / ".local/state"),
        "XDG_CACHE_HOME": str(home / ".cache"),
        "XDG_RUNTIME_DIR": str(root / "run"),
        "TMPDIR": str(root / "tmp"),
        "STUB_SYSTEMD": str(root / "systemd"),
        "PATH": f"{STUBS}{os.pathsep}{os.environ['PATH']}",
        "LANG": "C.UTF-8",
    }
    for name in ("XDG_RUNTIME_DIR", "TMPDIR", "STUB_SYSTEMD"):
        Path(env[name]).mkdir(parents=True, exist_ok=True)
    if server is not None:
        env.update(
            BIGSCREEN_SUITE_GITHUB=server.url, SSL_CERT_FILE=str(server.ca), CURL_CA_BUNDLE=str(server.ca)
        )
    return env


def calls(env: dict[str, str]) -> list[str]:
    log = Path(env["STUB_SYSTEMD"]) / "calls.log"
    return log.read_text().splitlines() if log.exists() else []


def installs(env: dict[str, str]) -> list[str]:
    log = Path(env["STUB_SYSTEMD"]) / "installs.log"
    return log.read_text().splitlines() if log.exists() else []
