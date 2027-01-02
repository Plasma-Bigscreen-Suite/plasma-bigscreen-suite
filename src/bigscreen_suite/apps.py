"""The applications: Stremio TV, Couchside, VacuumTube's Bigscreen Bridge build and Flimmer.

Each is installed the way its own project documents it, for this user only (`flatpak --user`),
and only from something checked first: a bundle against the checksum pinned in versions.toml, a
.flatpakref against the signing key pinned there, an installer against the release's SHA256SUMS
and the pin. What needs root (a system-wide Flatpak) is printed for the person to run, never run.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import flatpak
from .context import Context
from .fetch import FetchError, IntegrityError
from .findings import PROBLEM, WARNING
from .versions import Repository, newer

INSTALLED, KEPT, FAILED = "installed", "kept", "failed"
NEEDS_ROOT, UNAVAILABLE = "needs root steps", "not available"


def architecture(machine: str) -> str:
    """Flatpak's name for this machine's architecture."""
    return {"amd64": "x86_64", "arm64": "aarch64"}.get(machine.lower(), machine.lower())


@dataclass(frozen=True)
class App:
    key: str  # for --apps and --only
    repo: str  # its table in versions.toml, and its repository
    title: str
    app_id: str
    updates: str  # how it stays current, for status and the docs

    def pin(self, ctx: Context) -> Repository | None:
        return ctx.versions.repositories.get(self.repo)

    def releases(self, ctx: Context, pin: Repository) -> str:
        return f"{ctx.github}/{pin.owner or ctx.versions.organization}/{self.repo}/releases"

    def installed(self, ctx: Context) -> str | None:
        return flatpak.version(ctx.system, self.app_id)

    def update(self, ctx: Context) -> int:
        """Ask for an update now; exit status 0 or 1."""
        ctx.out(f"{self.key}: {self.updates}")
        return 0

    def uninstall(self, ctx: Context) -> int:
        code = flatpak.uninstall(ctx.system, self.app_id)
        ctx.out(f"{self.key}: {'removed' if code == 0 else f'flatpak uninstall failed (exit status {code})'}")
        return code

    def report(self, ctx: Context) -> dict:
        pin = self.pin(ctx)
        return {
            "app": self.key,
            "installed": self.installed(ctx),
            "tested": pin.version if pin else None,
            "updates": self.updates,
        }

    def diagnose(self, ctx: Context, found) -> None:
        """Add what is wrong with the installed application to `found` (doctor.Findings)."""


@dataclass(frozen=True)
class Bundle(App):
    """A Flatpak bundle attached to the project's releases, checked against versions.toml."""

    asset: str = ""  # its name, with {arch} and {version}
    unpinned: str = ""  # what install says when versions.toml pins no release
    note: str = ""  # what status adds

    def plan(self, ctx: Context) -> str:
        pin = self.pin(ctx)
        if pin is None or not pin.files:
            return f"{self.key}: no release pinned, nothing to install (see below)"
        return f"{self.key} {pin.version}: its Flatpak bundle, checked against the checksum in versions.toml"

    def install(self, ctx: Context, auto_update: bool) -> str:
        pin = self.pin(ctx)
        if pin is None or not pin.files:
            ctx.out(self.unpinned)
            return UNAVAILABLE
        have = self.installed(ctx)
        if have is not None and (have == "unknown" or not newer(pin.version, have)):
            ctx.out(f"{self.key} {have} is already installed; left as it is.")
            return KEPT
        return self._install(ctx, pin)

    def _install(self, ctx: Context, pin: Repository) -> str:
        arch = architecture(ctx.machine)
        name = self.asset.format(arch=arch, version=pin.version)
        digest = pin.pinned().get(name)
        if digest is None:
            ctx.out(f"{self.key}: versions.toml pins no {name}, so there is nothing checked for {arch}")
            return FAILED
        if flatpak.add_flathub(ctx.system) != 0:
            ctx.out(f"{self.key}: Flathub could not be added for this user (its runtime comes from there)")
            return FAILED
        downloads = ctx.paths.suite / "download"
        downloads.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=downloads) as folder:
            url = f"{self.releases(ctx, pin)}/download/{pin.tag}/{name}"
            try:
                bundle = ctx.fetcher.pinned(url, Path(folder) / name, digest)
            except IntegrityError as error:
                ctx.out(f"{self.key}: refused, nothing was installed: {error}")
                return FAILED
            except FetchError as error:
                ctx.out(f"{self.key}: {error}")
                return FAILED
            ctx.out(f"{self.key} {pin.version}: installing {name} for this user")
            code = ctx.system.call(
                [
                    "flatpak",
                    "install",
                    "--user",
                    "-y",
                    "--noninteractive",
                    "--or-update",
                    "--bundle",
                    str(bundle),
                ]
            )
        if code != 0:
            ctx.out(f"{self.key}: flatpak install failed (exit status {code})")
            return FAILED
        return INSTALLED

    def follow(self, ctx: Context) -> str | None:
        """Move an installed bundle to the release the suite has tested, when that is newer."""
        pin = self.pin(ctx)
        have = self.installed(ctx)
        if pin is None or not pin.files or have is None or have == "unknown" or not newer(pin.version, have):
            return None
        ctx.out(f"{self.key}: {have} is installed, the tested release is {pin.version}")
        return self._install(ctx, pin)

    def update(self, ctx: Context) -> int:
        result = self.follow(ctx)
        if result is None:
            ctx.out(f"{self.key}: at the tested release or newer; nothing to do")
        return 1 if result == FAILED else 0

    def report(self, ctx: Context) -> dict:
        return {**super().report(ctx), "note": self.note}

    def diagnose(self, ctx: Context, found) -> None:
        pin, have = self.pin(ctx), self.installed(ctx)
        if pin is not None and pin.files and have not in (None, "unknown") and newer(pin.version, have):
            found.add(
                WARNING,
                self.key,
                f"{have} is installed and the tested release is {pin.version}; ",
                "install it: bigscreen-suite update --only ",
                self.key,
                code="app.not-tested-version",
                found=have,
                wanted=pin.version,
                kind="command",
                fix=[f"bigscreen-suite update --only {self.key}"],
            )
        if have is not None and self.note:
            found.add(WARNING, self.key, self.note, code="app.no-bridge-control")


@dataclass(frozen=True)
class FlatpakRef(App):
    """A signed Flatpak repository, installed through its .flatpakref (Couchside)."""

    remote: str = ""  # the remote name the .flatpakref suggests

    def plan(self, ctx: Context) -> str:
        pin = self.pin(ctx)
        if pin is None or not pin.source:
            return f"{self.key}: nothing pinned to install from"
        return f"{self.key}: from its signed Flatpak repository, its signing key checked first"

    def install(self, ctx: Context, auto_update: bool) -> str:
        pin = self.pin(ctx)
        if pin is None or not pin.source:
            ctx.out(f"{self.key}: versions.toml names no address to install it from")
            return UNAVAILABLE
        have = self.installed(ctx)
        if have is not None:
            ctx.out(f"{self.key} {have} is already installed; left as it is ({self.updates}).")
            return KEPT
        if flatpak.add_flathub(ctx.system) != 0:
            ctx.out(f"{self.key}: Flathub could not be added for this user (its runtime comes from there)")
            return FAILED
        downloads = ctx.paths.suite / "download"
        downloads.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=downloads) as folder:
            ref = Path(folder) / f"{self.repo}.flatpakref"
            try:
                ctx.fetcher.download(pin.source, ref)
                self.check(ref.read_text(encoding="utf-8", errors="replace"), pin)
            except IntegrityError as error:
                ctx.out(f"{self.key}: refused, nothing was installed: {error}")
                return FAILED
            except FetchError as error:
                ctx.out(f"{self.key}: {error}")
                return FAILED
            ctx.out(f"{self.key}: installing from {pin.source} for this user")
            code = ctx.system.call(
                ["flatpak", "install", "--user", "-y", "--noninteractive", "--from", str(ref)]
            )
        if code != 0:
            ctx.out(f"{self.key}: flatpak install failed (exit status {code})")
            return FAILED
        return INSTALLED

    def check(self, text: str, pin: Repository) -> dict[str, str]:
        """The .flatpakref's fields, when it names this application and carries the pinned key.

        Only its [Flatpak Ref] group counts, the one Flatpak reads; a key given twice is refused,
        as Flatpak would use the last one.
        """
        fields: dict[str, str] = {}
        group = ""
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("["):
                group = line
                continue
            key, equals, value = line.partition("=")
            if not equals or group != "[Flatpak Ref]":
                continue
            if key.strip() in fields:
                raise IntegrityError(f"{pin.source} names {key.strip()} more than once")
            fields[key.strip()] = value.strip()
        if fields.get("Name") != self.app_id:
            raise IntegrityError(f"{pin.source} is not for {self.app_id}")
        if not fields.get("Url", "").startswith("https://"):
            raise IntegrityError(f"{pin.source} does not name an https:// repository")
        try:
            key = base64.b64decode(fields.get("GPGKey", ""), validate=True)
        except (binascii.Error, ValueError):
            key = b""
        if not key or hashlib.sha256(key).hexdigest() != pin.signing_key:
            raise IntegrityError(f"{pin.source} does not carry the signing key pinned in versions.toml")
        return fields

    def repository(self, pin: Repository) -> str:
        """The repository's address, next to its .flatpakref."""
        return pin.source.rsplit("/", 1)[0] + "/repo/"

    def uninstall(self, ctx: Context) -> int:
        origin = (flatpak.info(ctx.system, self.app_id) or {}).get("origin")
        code = super().uninstall(ctx)
        if code == 0 and origin == self.remote:
            ctx.system.call(["flatpak", "remote-delete", "--user", "--force", self.remote])
        return code

    def diagnose(self, ctx: Context, found) -> None:
        pin = self.pin(ctx)
        fields = flatpak.info(ctx.system, self.app_id)
        if pin is None or not pin.source or fields is None:
            return
        origin = fields.get("origin", "")
        url = flatpak.remotes(ctx.system).get(origin, "")
        wanted = self.repository(pin)
        if url and url.rstrip("/") != wanted.rstrip("/"):
            found.add(
                PROBLEM,
                self.key,
                f"it updates from {url}, which is not its repository any more, so no update arrives; fix: ",
                f"flatpak remote-modify --user --url={wanted} {origin} && ",
                f"flatpak update --user -y {self.app_id}",
                code="app.wrong-repository",
                found=url,
                wanted=wanted,
                kind="command",
                fix=[
                    f"flatpak remote-modify --user --url={wanted} {origin}",
                    f"flatpak update --user -y {self.app_id}",
                ],
            )


@dataclass(frozen=True)
class Overlay(App):
    """VacuumTube: Flathub's application for the whole system, and the organization's Bigscreen
    Bridge build of it for this user, made and kept current by the project's own updater."""

    updater: str = "vacuumtube-bridge-update"

    @property
    def timer(self) -> str:
        return f"{self.updater}.timer"

    @property
    def service(self) -> str:
        return f"{self.updater}.service"

    def program(self, ctx: Context) -> Path:
        return ctx.paths.bin / self.updater

    def records(self, ctx: Context) -> Path:
        return ctx.paths.state_home / "vacuumtube-bridge"

    def _record(self, ctx: Context, name: str) -> list[str]:
        try:
            return (self.records(ctx) / name).read_text(encoding="utf-8").split()
        except OSError:
            return []

    def root_steps(self, ctx: Context) -> list[str]:
        root = ctx.guide().root
        return [
            root(f"flatpak remote-add --system --if-not-exists {flatpak.FLATHUB_NAME} {flatpak.FLATHUB}"),
            root(f"flatpak install --system -y {flatpak.FLATHUB_NAME} {self.app_id}"),
        ]

    def installed(self, ctx: Context) -> str | None:
        """The Bigscreen Bridge release built in; "not built yet"; None without the updater."""
        if not self.program(ctx).exists():
            return None
        built = self._record(ctx, "installed")
        return built[0].removeprefix("v") if built else "not built yet"

    def plan(self, ctx: Context) -> str:
        pin = self.pin(ctx)
        if pin is None or pin.entry is None:
            return f"{self.key}: nothing pinned to install"
        return (
            f"{self.key} {pin.version}: its own install.sh and updater, checked against SHA256SUMS first "
            "(Flathub's VacuumTube for the whole system must be there already)"
        )

    def install(self, ctx: Context, auto_update: bool) -> str:
        pin = self.pin(ctx)
        if pin is None or pin.entry is None:
            ctx.out(f"{self.key}: versions.toml pins no release of {self.repo}")
            return UNAVAILABLE
        if flatpak.info(ctx.system, self.app_id, "--system") is None:
            ctx.out(
                f"{self.key}: the Bigscreen Bridge build is made from Flathub's VacuumTube installed for "
                "the whole system, which needs root. Run these, then this install again:"
            )
            for line in self.root_steps(ctx):
                ctx.out(f"    {line}")
            return NEEDS_ROOT
        if self.installed(ctx) is not None and not ctx.services.unit(self.timer).missing:
            ctx.out(f"{self.key}: its updater is already installed; left as it is ({self.updates}).")
            return KEPT if auto_update or self._updates_off(ctx) else FAILED
        code = self._run(ctx, pin, [], with_updater=True)
        if code is None:
            return FAILED
        if code != 0:
            ctx.out(f"{self.key}: its installer failed (exit status {code})")
            return FAILED
        if not auto_update:
            ctx.services.disable(self.timer)
        # The build itself is the updater's work; it runs now rather than at night.
        ctx.services.start(self.service)
        ctx.out(f"{self.key}: building it now; see {ctx.services.logs(self.service)}")
        return INSTALLED

    def _updates_off(self, ctx: Context) -> bool:
        if ctx.services.unit(self.timer).idle or ctx.services.disable(self.timer) == 0:
            return True
        disable = ctx.services.command("disable", self.timer)
        ctx.out(f"{self.key}: {self.timer} could not be switched off; try: {disable}")
        return False

    def _run(self, ctx: Context, pin: Repository, args: list[str], with_updater: bool) -> int | None:
        """Download the release's install.sh (and the updater, which it installs from beside it),
        check them, and run install.sh; None when nothing could be run."""
        entry = pin.entry
        assert entry is not None
        pins = {entry.asset: entry.sha256, **(pin.pinned() if with_updater else {})}
        downloads = ctx.paths.suite / "download"
        downloads.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=downloads) as folder:
            try:
                files = ctx.fetcher.verified(self.releases(ctx, pin), pin.tag, list(pins), Path(folder), pins)
            except IntegrityError as error:
                ctx.out(f"{self.key}: refused, nothing was run: {error}")
                return None
            except FetchError as error:
                ctx.out(f"{self.key}: {error}")
                return None
            ctx.out(f"{self.key} {pin.version}: running its {entry.asset} {' '.join(args)}".rstrip())
            return ctx.system.script(files[entry.asset], args)

    def update(self, ctx: Context) -> int:
        if ctx.services.start(self.service) == 0:
            ctx.out(f"{self.key}: its own updater is running ({self.service})")
            return 0
        ctx.out(f"{self.key}: {self.service} could not be started")
        return 1

    def uninstall(self, ctx: Context) -> int:
        pin = self.pin(ctx)
        code = (
            None
            if pin is None or pin.entry is None
            else self._run(ctx, pin, ["--remove"], with_updater=False)
        )
        if code is None:
            ctx.out(
                f"{self.key}: its uninstaller could not be run; it is the release's install.sh --remove: "
                f"https://github.com/{ctx.versions.organization}/{self.repo}/releases/latest/download/install.sh"
            )
            return 1
        ctx.out(f"{self.key}: {'removed' if code == 0 else f'its uninstaller failed (exit status {code})'}")
        return code

    def state(self, ctx: Context) -> dict:
        system = flatpak.info(ctx.system, self.app_id, "--system")
        built = self._record(ctx, "installed")
        refused = self._record(ctx, "refused")
        return {
            "flathub": (system or {}).get("version") if system is not None else None,
            "built": built[0] if built else None,
            "refused": refused[0] if refused else None,
        }

    def report(self, ctx: Context) -> dict:
        timer = ctx.services.unit(self.timer)
        updates = "missing" if timer.missing else ("on" if timer.enabled else "off")
        return {**super().report(ctx), **self.state(ctx), "timer": updates}

    def diagnose(self, ctx: Context, found) -> None:
        if self.installed(ctx) is None:
            return
        seen = self.state(ctx)
        if seen["flathub"] is None:
            steps = self.root_steps(ctx)
            found.add(
                PROBLEM,
                self.key,
                "Flathub's VacuumTube is not installed for the whole system, so nothing can be built; ",
                "run: ",
                " && ".join(steps),
                code="app.no-system-flatpak",
                kind="command",
                fix=steps,
            )
        elif seen["refused"]:
            found.add(
                WARNING,
                self.key,
                f"Bigscreen Bridge {seen['refused']} is made for another VacuumTube version than Flathub's ",
                f"{seen['flathub']}, so it was not built; Flathub's VacuumTube runs unchanged and the ",
                "updater tries again every day (it builds once Flathub ships the version that release ",
                "is for)",
                code="app.other-version",
            )
        elif seen["built"] is None:
            build = ctx.services.command("start", self.service)
            found.add(
                WARNING,
                self.key,
                f"not built yet; build it now: {build}, ",
                f"then see {ctx.services.logs(self.service)}",
                code="app.not-built",
                kind="command",
                fix=[build],
            )
        timer = ctx.services.unit(self.timer)
        if timer.missing:
            found.add(
                PROBLEM,
                self.key,
                "its update timer is missing; run: bigscreen-suite install --apps vacuumtube",
                code="update.timer-missing",
                kind="command",
                fix=["bigscreen-suite install --apps vacuumtube"],
            )
        elif not timer.enabled:
            enable = ctx.services.command("enable", self.timer)
            found.add(
                WARNING,
                self.key,
                f"its automatic updates are off; to turn them on: {enable}",
                code="update.off",
                kind="command",
                fix=[enable],
            )


FLIMMER = "https://github.com/jclsn/flimmer"
FLIMMER_BRIDGE = (
    "Bigscreen Bridge cannot control Flimmer: that needs code upstream has not merged "
    "(it is only on the organization's fork, which the suite does not install)"
)

APPS = (
    Bundle(
        "stremio-tv",
        "stremio-tv",
        "Stremio TV",
        "io.github.shreyasajj.StremioTV",
        "by the suite: its nightly run moves it to the release the suite has tested (checked against "
        "the pinned checksum)",
        asset="stremio-tv-{arch}.flatpak",
    ),
    FlatpakRef(
        "couchside",
        "couchside",
        "Couchside",
        "io.github.shreyasajj.Couchside",
        "it updates itself (Settings > Updates) from its signed repository; flatpak update does too",
        remote="couchside",
    ),
    Overlay(
        "vacuumtube",
        "VacuumTube",
        "VacuumTube",
        "rocks.shy.VacuumTube",
        "Flathub updates VacuumTube; its own daily timer (vacuumtube-bridge-update) rebuilds the "
        "Bigscreen Bridge build after a new release or a Flathub update",
    ),
    Bundle(
        "flimmer",
        "flimmer",
        "Flimmer",
        "io.github.jclsn.Flimmer",
        "by the suite, once upstream has a release pinned in versions.toml",
        asset="flimmer-{version}-{arch}.flatpak",
        unpinned=(
            f"flimmer: upstream ({FLIMMER}) has published no release yet, so there is nothing the suite "
            "can check and install; nothing was done. Its README's other way is building it with "
            "flatpak-builder --user from packaging/flatpak/io.github.jclsn.Flimmer.yml (Qt 6.11)."
        ),
        note=FLIMMER_BRIDGE,
    ),
)
BY_KEY = {app.key: app for app in APPS}
