"""Fake GitHub releases over local HTTPS, fake component installers, and a television's HOME.

`ReleaseServer` answers the three kinds of address the suite uses, under
`https://127.0.0.1:<port>/<organization>/<repo>/releases/`: `latest` (a redirect to
`tag/<tag>`), `tag/<tag>`, and `download/<tag>/<file>`. Its certificate is signed by a CA made
for the test run; clients trust that CA through SSL_CERT_FILE / CURL_CA_BUNDLE or an SSL context,
never by turning verification off.
"""

from __future__ import annotations

import base64
import hashlib
import json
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
                if "Transfer-Encoding" not in headers:
                    headers.setdefault("Content-Length", str(len(body)))
                for name, value in headers.items():
                    self.send_header(name, value)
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
        if len(parts) >= 4 and parts[2] == "releases":
            # The organization's repositories by name; anyone else's (upstream) as owner/name.
            owner, rest = parts[0], parts[3:]
            repo = parts[1] if owner == ORGANIZATION else f"{owner}/{parts[1]}"
            base = f"/{owner}/{parts[1]}/releases"
            latest = self.latest.get(repo)
            if rest == ["latest"] and latest:
                return 302, {"Location": f"{base}/tag/{latest}"}, b""
            if len(rest) == 3 and rest[:2] == ["latest", "download"] and latest:
                # As on GitHub: releases/latest/download/<file> is that file of the latest release.
                return 302, {"Location": f"{base}/download/{latest}/{rest[2]}"}, b""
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
# enable the service and (unless --no-auto-update) the update timer. The bridge's and Remote's put
# their settings screen's QML where the real ones do; it imports KDE Bigscreen UI when
# FAKE_SCREEN_IMPORTS names the component's repository (a release whose screen has adopted it).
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
uninstall=0
case " $* " in
    *" --uninstall "*) uninstall=1 ;;
esac
[ "$(basename "$0")" != uninstall.sh ] || uninstall=1
case $uninstall in
    1)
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
    screen=$data/releases/$version/bigscreen-status
elif [ "$repo" = bigscreen-remote ]; then
    mkdir -p "$data/venv/lib/python3.12/site-packages/bigscreen_remote-$version.dist-info"
    cp "$0" "$data/uninstall.sh"
    screen=$data/ui
else
    share=$data/releases/$version/share/$repo
    [ "$repo" != plasma-assist ] || share=$share/packaging
    mkdir -p "$share"
    cp "$0" "$share/install.sh"
    ln -sfn "$data/releases/$version" "$data/current"
fi
if [ -n "${screen:-}" ]; then
    rm -rf "$screen"
    mkdir -p "$screen/components"
    printf 'import QtQuick\nimport QtQuick.Window\n' >"$screen/Main.qml"
    case ",${FAKE_SCREEN_IMPORTS:-}," in
        *",$repo,"*) printf 'import QtQuick\nimport org.kde.bigscreen.ui as BigscreenUI\n' ;;
        *) printf 'import QtQuick\nimport org.kde.bigscreen as Bigscreen\n' ;;
    esac >"$screen/components/Card.qml"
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

# What the golden records do not have, as the installer's text is in them (`recorded`). The real
# bridge makes --no-auto-update its setting, keeps that otherwise, and lets it decide about the timer.
# FAKE_BREAK names a repository whose installer breaks off before it enables anything, FAKE_HALF one
# whose installer breaks off when the release is there and its units are not, nor an uninstaller.
KEEP = """    ! grep -q '"auto": false' "$config/config.json" 2>/dev/null || auto=0\n"""
BREAK = """[ "${FAKE_BREAK:-}" != "$repo" ] || { echo "$repo: breaks off as asked" >&2; exit 6; }\n"""
HALF = """[ "${FAKE_HALF:-}" != "$repo" ] || {
    rm -f "$data/uninstall.sh"
    echo "$repo: breaks off half way as asked" >&2
    exit 7
}
"""
SINCE = {
    'mkdir -p "$units"\n': HALF,
    "    [ $auto = 0 ] || on=true\n": KEEP,
    'systemctl --user enable --now "$repo.service"\n': BREAK,
}

# What a component's installer does once it knows of other service managers (docs/contracts.md,
# section 19): told of one, it leaves its units out, describes its services in services.json, and
# restarts and checks them through `bigscreen-suite service`, going back to the release before when
# the new one does not stay up. Its services are real programs. $STUB_SYSTEMD/broken names
# "<repo> <version>" that end at once.
PORTABLE_REMOVE = r"""if [ $uninstall = 1 ]; then
    [ "${FAKE_KEEP:-}" != "$repo" ] || { echo "$repo: the fake uninstaller fails as asked" >&2; exit 5; }
fi
if [ -n "${BIGSCREEN_SERVICE_BACKEND:-}" ] && [ $uninstall = 1 ]; then
    rm -rf "$data"
    exit 0
fi
"""
PORTABLE = r"""control() {
    if [ -n "${BIGSCREEN_SERVICE_BACKEND:-}" ]; then
        "$HOME/.local/bin/bigscreen-suite" service "$@" "$repo.service"
    else
        systemctl --user "$@" "$repo.service"
    fi
}
mkdir -p "$data/bin"
rm -rf "$data/before"
if [ -e "$data/version" ]; then
    mkdir "$data/before"
    cp -R "$data/bin" "$data/version" "$data/before"
fi
echo "$version" >"$data/version"
cat >"$data/bin/serve" <<END
#!/bin/sh
echo "$repo $version serves on \${WAYLAND_DISPLAY:-no display}" >>"$STUB_SYSTEMD/ran.log"
if grep -qx "$repo $version" "$STUB_SYSTEMD/broken" 2>/dev/null; then exit 3; fi
exec sleep 86400
END
cat >"$data/bin/update" <<END
#!/bin/sh
echo "$repo $version updates for \${BIGSCREEN_SERVICE_BACKEND:-systemd}" >>"$STUB_SYSTEMD/ran.log"
END
chmod 755 "$data/bin/serve" "$data/bin/update"
if [ -n "${BIGSCREEN_SERVICE_BACKEND:-}" ]; then
    cat >"$data/services.json" <<END
{"schema": 1, "services": [
  {"name": "$repo", "description": "$repo $version", "program": ["$data/bin/serve"],
   "restart": {"when": "on-failure", "delay": 0.1, "limit": 3, "within": 30}, "after": ["session"]},
  {"name": "$repo-update", "description": "$repo: update", "program": ["$data/bin/update"],
   "restart": {"when": "no"}, "schedule": {"at": "04:40", "spread": 1800, "after_session": 120}}
]}
END
else
    mkdir -p "$units"
    cat >"$units/$repo.service" <<END
[Unit]
StartLimitBurst=3
StartLimitIntervalSec=30
[Service]
ExecStart=$data/bin/serve
Restart=on-failure
RestartSec=0.1
[Install]
WantedBy=default.target
END
    printf '[Service]\nType=oneshot\nExecStart=%s\n' "$data/bin/update" >"$units/$repo-update.service"
    printf '[Timer]\nOnCalendar=04:40\n[Install]\nWantedBy=timers.target\n' >"$units/$repo-update.timer"
    systemctl --user daemon-reload
    systemctl --user enable --now "$repo.service"
    verb=enable
    [ $auto = 1 ] || verb=disable
    systemctl --user $verb --now "$repo-update.timer"
fi
[ -e "$data/before" ] || exit 0
control restart
# Up is 0 several times on end: one that keeps ending is active for a moment at each new start.
verb=is-active
[ -z "${BIGSCREEN_SERVICE_BACKEND:-}" ] || verb=status
tries=0
up=0
while [ $tries -lt 40 ]; do
    sleep 0.3
    tries=$((tries + 1))
    if control $verb >/dev/null; then up=$((up + 1)); else up=0; fi
    [ $up -lt 5 ] || exit 0
done
before=$(cat "$data/before/version")
echo "$repo $version does not stay up; back to $before" >&2
cp -R "$data/before/bin" "$data/before/version" "$data"
[ ! -L "$data/current" ] || ln -sfn "$data/releases/$before" "$data/current"
[ -n "${BIGSCREEN_SERVICE_BACKEND:-}" ] || systemctl --user reset-failed "$repo.service"
control restart
exit 6
"""

ENTRY = {
    "bigscreen-bridge": ("install.sh", 'args = ["--version", "{version}"]', "BIGSCREEN_PIN"),
    "plasma-glance": ("get.sh", 'env = { PLASMA_GLANCE_VERSION = "v{version}" }', "PLASMA_GLANCE_VERSION"),
    "plasma-ambient": ("get.sh", 'env = { PLASMA_AMBIENT_VERSION = "v{version}" }', "PLASMA_AMBIENT_VERSION"),
    "plasma-assist": ("get.sh", 'env = { PLASMA_ASSIST_VERSION = "v{version}" }', "PLASMA_ASSIST_VERSION"),
    "bigscreen-remote": (
        "get.sh",
        'env = { BIGSCREEN_REMOTE_VERSION = "v{version}" }',
        "BIGSCREEN_REMOTE_VERSION",
    ),
}


def installer(repo: str, version: str, portable: bool = False, recorded: bool = False) -> bytes:
    pin = ENTRY[repo][2]
    text = INSTALLER
    for line, before in () if recorded else SINCE.items():
        assert text.count(line) == 1
        text = text.replace(line, before + line)
    if portable:
        text = text.replace("case $uninstall in\n", PORTABLE_REMOVE + "case $uninstall in\n")
        text = text[: text.index('mkdir -p "$units"\n')] + PORTABLE
    text = text.replace("@REPO@", repo).replace("@VERSION@", version).replace("@PIN@", pin)
    return text.encode()


def publish_components(
    server: ReleaseServer, version: str = "1.0.0", portable: bool = False, recorded: bool = False
) -> str:
    """Publish every component at `version`; returns the versions.toml that pins them. `portable`:
    releases that also run where there is no systemd."""
    lines = ["schema = 1", f'organization = "{ORGANIZATION}"', ""]
    for repo, (asset, run, _) in ENTRY.items():
        data = installer(repo, version, portable, recorded)
        server.publish(repo, f"v{version}", {asset: data})
        digest = hashlib.sha256(data).hexdigest()
        lines += [f"[repositories.{repo}]", f'version = "{version}"']
        lines += [f'entry = {{ asset = "{asset}", sha256 = "{digest}" }}', run, ""]
    lines += ["[repositories.ha-bigscreen-bridge]", 'version = "0.7.0"', ""]
    lines += publish_apps(server, version)
    return "\n".join(lines)


# The applications. Stremio TV's bundles are text files the stub flatpak reads; Couchside's
# .flatpakref is served from a page like GitHub Pages; VacuumTube's installer and updater are the
# real files of its release v100.0.0, so the pins are the ones in versions.toml.
VACUUMTUBE = HERE / "vacuumtube"
SIGNING_KEY = b"the test signing key"
STREMIO = "io.github.shreyasajj.StremioTV"
FLIMMER = "io.github.jclsn.Flimmer"


def bundle(app_id: str, version: str) -> bytes:
    return f"bundle {app_id} {version}\n".encode()


def flatpakref(
    server: ReleaseServer, key: bytes = SIGNING_KEY, name: str = "io.github.shreyasajj.Couchside"
) -> bytes:
    lines = [
        "[Flatpak Ref]",
        f"Name={name}",
        "Branch=master",
        f"Url={server.url}/couchside/repo/",
        "SuggestRemoteName=couchside",
        "RuntimeRepo=https://dl.flathub.org/repo/flathub.flatpakrepo",
        "IsRuntime=false",
        f"GPGKey={base64.b64encode(key).decode()}",
    ]
    return ("\n".join(lines) + "\n").encode()


def publish_apps(server: ReleaseServer, version: str = "1.0.0") -> list[str]:
    """Publish Stremio TV, Couchside and VacuumTube; returns their versions.toml tables."""
    names = {arch: f"stremio-tv-{arch}.flatpak" for arch in ("x86_64", "aarch64")}
    # Like its releases up to 0.8.1: the bundles, and no SHA256SUMS.
    server.publish(
        "stremio-tv", f"v{version}", {name: bundle(STREMIO, version) for name in names.values()}, sums=False
    )
    digest = hashlib.sha256(bundle(STREMIO, version)).hexdigest()
    pins = ", ".join(f'"{name}" = "{digest}"' for name in names.values())
    server.pages["/couchside/couchside.flatpakref"] = flatpakref(server)
    files = {name: (VACUUMTUBE / name).read_bytes() for name in ("install.sh", "vacuumtube-bridge-update")}
    server.publish("VacuumTube", "v100.0.0", files)
    sha = {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}
    return [
        "[repositories.stremio-tv]",
        f'version = "{version}"',
        f"files = {{ {pins} }}",
        "",
        "[repositories.couchside]",
        'version = "0.10.0"',
        f'source = "{server.url}/couchside/couchside.flatpakref"',
        f'signing_key = "{hashlib.sha256(SIGNING_KEY).hexdigest()}"',
        "",
        "[repositories.VacuumTube]",
        'version = "100.0.0"',
        f'entry = {{ asset = "install.sh", sha256 = "{sha["install.sh"]}" }}',
        f'files = {{ "vacuumtube-bridge-update" = "{sha["vacuumtube-bridge-update"]}" }}',
        "",
    ]


def publish_flimmer(server: ReleaseServer, version: str = "1.0.0") -> list[str]:
    """Publish an upstream Flimmer release (bundles, no SHA256SUMS); returns its table."""
    files = {f"flimmer-{version}-{arch}.flatpak": bundle(FLIMMER, version) for arch in ("x86_64", "aarch64")}
    server.publish("jclsn/flimmer", f"v{version}", files, sums=False)
    digest = hashlib.sha256(bundle(FLIMMER, version)).hexdigest()
    pins = ", ".join(f'"flimmer-{{version}}-{arch}.flatpak" = "{digest}"' for arch in ("x86_64", "aarch64"))
    return [
        "[repositories.flimmer]",
        f'version = "{version}"',
        'owner = "jclsn"',
        f"files = {{ {pins} }}",
        "",
    ]


def flatpak_state(env: dict[str, str]) -> dict:
    """What the stub flatpak has installed: {"user": {...}, "system": {...}, "remotes": {...}}."""
    path = Path(env["STUB_SYSTEMD"]) / "flatpak.json"
    return json.loads(path.read_text()) if path.exists() else {"user": {}, "system": {}, "remotes": {}}


def set_flatpak(env: dict[str, str], value: dict) -> None:
    (Path(env["STUB_SYSTEMD"]) / "flatpak.json").write_text(json.dumps(value))


def system_vacuumtube(env: dict[str, str], version: str = "2.1.1") -> None:
    """Flathub's VacuumTube installed for the whole system, as root would have done."""
    value = flatpak_state(env)
    value.setdefault("system", {})["rocks.shy.VacuumTube"] = {"version": version, "origin": "flathub"}
    set_flatpak(env, value)


def flatpak_calls(env: dict[str, str]) -> list[str]:
    log = Path(env["STUB_SYSTEMD"]) / "flatpak.log"
    return log.read_text().splitlines() if log.exists() else []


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
        # What Bigscreen Remote needs from root, done: the input group and a writable uinput.
        "BIGSCREEN_REMOTE_GROUPS": "tv input",
        "BIGSCREEN_REMOTE_UINPUT": str(root / "uinput"),
        # What the system has: a healthy KDE neon television (tests/unit/test_probe_platforms.py).
        "BIGSCREEN_PROBE_FACTS": str(HERE / "facts/neon.json"),
    }
    (root / "uinput").touch()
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
