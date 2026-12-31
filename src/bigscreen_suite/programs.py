"""Which of a release's compiled programs fits this system (docs/contracts.md, section 18).

A component's installer finds out whether a prebuilt program runs here by running it. The suite
looks first: at what the release says of its builds (artifacts.json), then at the files themselves,
read and never run. When none fits, the installer is told to build from the release's source.
"""

from __future__ import annotations

import json
import tarfile
from dataclasses import dataclass, field
from pathlib import Path

from . import probe
from .components import Component
from .context import Context
from .fetch import FetchError, IntegrityError
from .versions import Repository

MANIFEST = "artifacts.json"
SCHEMA = 1
PREBUILT, BUILD = "prebuilt", "build"
# Where a release with artifacts.json finds the archive that was chosen and checked for it.
ARCHIVE = "BIGSCREEN_ARTIFACT"
MOST = 512 * 1024 * 1024  # bytes an archive may unpack to


@dataclass
class Fit:
    source: str = ""  # PREBUILT, BUILD, or "" when the release brings nothing to choose from
    args: list[str] = field(default_factory=list)  # for the component's installer
    env: dict[str, str] = field(default_factory=dict)
    reasons: list[tuple[str, str]] = field(default_factory=list)  # why builds were passed over

    @property
    def codes(self) -> list[str]:
        return list(dict.fromkeys(code for code, _ in self.reasons))

    @property
    def why(self) -> str:
        return "; ".join(dict.fromkeys(what for _, what in self.reasons))


def builds(text: str, component: str) -> list[dict]:
    """The builds artifacts.json lists. It passed its checksum, so one that cannot be read is a
    release this suite is too old for, or a broken one: IntegrityError."""
    try:
        raw = json.loads(text)
        if raw["schema"] != SCHEMA or raw["component"] != component:
            raise ValueError(f"schema {raw['schema']} for {raw['component']}")
        entries = raw["artifacts"]
        for entry in entries:
            probe.Said(entry)
            if not all(isinstance(entry[key], str) for key in ("asset", "sha256")) or "/" in entry["asset"]:
                raise ValueError("an asset without a plain name or checksum")
    except (ValueError, KeyError, TypeError) as error:
        raise IntegrityError(f"{MANIFEST} of {component} cannot be used: {error}") from None
    return entries


def unpack(archive: Path, folder: Path) -> None:
    """Unpack a checked archive; links and names that lead out of the folder are refused."""
    try:
        with tarfile.open(archive) as tar:
            if sum(member.size for member in tar) > MOST:
                raise IntegrityError(f"{archive.name} unpacks to more than {MOST} bytes")
            tar.extractall(folder, filter="data")
    except (tarfile.TarError, OSError, EOFError) as error:
        raise IntegrityError(f"{archive.name} cannot be unpacked: {error}") from None


def judge(ctx: Context, component: Component, pin: Repository, folder: Path) -> Fit:
    """`choose`, but an error in it that says nothing about the release is kept for `advice.faults`
    and leaves the choice to the installer, as before the suite made one."""
    refused = None
    with ctx.guarded():
        try:
            return choose(ctx, component, pin, folder)
        except (FetchError, IntegrityError) as error:
            refused = error
    if refused is not None:
        raise refused
    return Fit()


def choose(ctx: Context, component: Component, pin: Repository, folder: Path) -> Fit:
    """The first build of the release that fits, or a build from source. Downloads into `folder`;
    raises FetchError, or IntegrityError when something is not what its checksum says."""
    if not component.compiled:
        return Fit()
    releases, host = ctx.releases(component.repo), ctx.host()
    listed = ctx.fetcher.listed(releases, pin.tag, folder)
    described = MANIFEST in listed
    if described:
        manifest = ctx.fetcher.verified(releases, pin.tag, [MANIFEST], folder)[MANIFEST]
        entries = builds(manifest.read_text(encoding="utf-8"), component.repo)
    else:
        # What the one name has always meant: x86_64 with glibc. The file says the rest.
        name = f"{component.repo}-{pin.version}-x86_64.tar.gz"
        if name not in listed:
            return Fit()
        entries = [{"asset": name, "sha256": listed[name]}]
    fit = Fit(BUILD, list(component.build_args), dict(component.build_env))
    for number, entry in enumerate(entries):
        if described:
            wrong = probe.unfit(host, entry)
        else:
            own = host.own_elf()
            wrong = (
                [] if own and own.machine == "x86_64" else [("binary.machine-mismatch", "it is for x86_64")]
            )
        if not wrong:
            asset, place = entry["asset"], folder / f"unpacked-{number}"
            pins = {asset: entry["sha256"]}
            archive = ctx.fetcher.verified(releases, pin.tag, [asset], folder, pins)[asset]
            unpack(archive, place)
            wrong = probe.unpacked(host, str(place))
            if wrong and described:
                wrong = [("binary.manifest-mismatch", f"{asset} is not what {MANIFEST} says"), *wrong]
        if not wrong:
            env = {ARCHIVE: str(archive)} if described else {}
            return Fit(PREBUILT, [], env, fit.reasons)
        fit.reasons += wrong
    return fit
