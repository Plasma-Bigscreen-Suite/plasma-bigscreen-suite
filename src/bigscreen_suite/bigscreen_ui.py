"""KDE Bigscreen UI (`org.kde.bigscreen.ui`): which installed screens need it, whether this
television has a copy that fits, and the commands that get one.

Only reads: files, and `qtpaths6 --query`. The suite never builds, downloads or installs the
library, never runs anything as root and never changes Plasma; it prints the commands. A missing
or unfitting library is a warning about the screens that import it, never a problem: every
service keeps running without it (docs/contracts.md, section 13).

Where a screen finds the module, in the order Qt searches: the private prefix
`$XDG_DATA_HOME/bigscreen-suite/bigscreen-ui` (which the launchers put on QML_IMPORT_PATH when it
exists), then Qt's own QML directory (a distribution package, or a build installed in /usr).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from .components import Component
from .context import Context, library_version, runtime_qt
from .versions import VERSION, Library

NAME = "bigscreen-ui"
MODULE = "org.kde.bigscreen.ui"
FOLDER = Path("org/kde/bigscreen/ui")
WARNING = "warning"
PRIVATE = "the private prefix"
DOCS = "https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/blob/main/docs/install.md"
IMPORT = re.compile(r"^\s*import\s+org\.kde\.bigscreen\.ui\b", re.MULTILINE)
TRIPLETS = {"x86_64": "x86_64-linux-gnu", "amd64": "x86_64-linux-gnu", "aarch64": "aarch64-linux-gnu"}
TRIPLETS["arm64"] = TRIPLETS["aarch64"]
# The plugin's Qt version is in its ELF note `.note.qt.metadata` (owner "qt-project!"): a header
# of metadata version, Qt major, Qt minor. It sits near the start of the file.
QT_NOTE = b"qt-project!\x00"
HEAD = 1 << 16
# What the module needs from KDE Frameworks at run time, and the KDE neon package of each.
FRAMEWORKS = {
    "libKF6ColorScheme.so.6": "kf6-kcolorscheme",
    "libKF6ConfigCore.so.6": "kf6-kconfig",
    "libKF6CoreAddons.so.6": "kf6-kcoreaddons",
    "libKF6I18n.so.6": "kf6-ki18n",
}
KIRIGAMI = Path("org/kde/kirigami/qmldir")
BUILD_PACKAGES = (
    "cmake g++ git gettext kf6-extra-cmake-modules qt6-base-dev qt6-declarative-dev "
    "kf6-kirigami-dev kf6-ki18n-dev kf6-kcolorscheme-dev kf6-kcoreaddons-dev"
)


@dataclass(frozen=True)
class Found:
    """A copy of the module: where, which version, and the Qt it was built for ("" unknown)."""

    folder: Path
    where: str  # "the private prefix" or "Qt's QML directory"
    version: str
    built_for: str  # "6.12" from the plugin, or "6.12.0" from BUILD-INFO
    commit: str  # from BUILD-INFO, "" unknown


def needs(component: Component, ctx: Context) -> bool:
    """Whether the installed release's screen imports the module: the screen declares it by its
    import, so an older release, or one rolled back, needs nothing."""
    folder = component.screen_folder(ctx.paths)
    if folder is None or not folder.is_dir():
        return False
    for qml in sorted(folder.rglob("*.qml")):
        if IMPORT.search(qml.read_text(encoding="utf-8", errors="replace")):
            return True
    return False


def prefix(ctx: Context) -> Path:
    """The private prefix, the one place launchers, `doctor` and the docs agree on."""
    return ctx.paths.suite / NAME


def prefix_qml(ctx: Context) -> Path:
    """The private prefix's QML directory for this machine (Debian-family layout)."""
    triplet = TRIPLETS.get(ctx.machine.lower(), f"{ctx.machine.lower()}-linux-gnu")
    return prefix(ctx) / "lib" / triplet / "qml"


def qt_qml(ctx: Context) -> Path | None:
    """Qt's own QML directory: what `qtpaths6` says, else the first `<libdir>/qt6/qml`."""
    said = (ctx.system.output(["qtpaths6", "--query", "QT_INSTALL_QML"]) or "").strip()
    if said.startswith("/"):
        return Path(said)
    for folder in ctx.libdirs:
        if (Path(folder) / "qt6/qml").is_dir():
            return Path(folder) / "qt6/qml"
    return None


def _built_for(folder: Path) -> str:
    """Qt major.minor the plugin in `folder` was built for, from its ELF note; "" unknown."""
    for plugin in sorted(folder.glob("lib*plugin.so")):
        with plugin.open("rb") as file:
            head = file.read(HEAD)
        at = head.find(QT_NOTE)
        header = head[at + len(QT_NOTE) : at + len(QT_NOTE) + 3] if at >= 0 else b""
        if len(header) == 3 and header[1] == 6:
            return f"{header[1]}.{header[2]}"
    return ""


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""


def _copy(folder: Path, where: str) -> Found | None:
    if not (folder / "qmldir").is_file():
        return None
    version = _read(folder / "kde-qmlmodule.version").strip()
    info = dict(line.split("=", 1) for line in _read(folder / "BUILD-INFO").splitlines() if "=" in line)
    qt = info.get("qt", "")
    built_for = qt if VERSION.fullmatch(qt) else _built_for(folder)
    version = version if VERSION.fullmatch(version) else ""
    return Found(folder, where, version, built_for, info.get("commit", ""))


def find(ctx: Context, qml: Path | None) -> Found | None:
    """The copy a screen loads: the private prefix's first, then the one in Qt's QML directory
    `qml` (qt_qml); None when neither."""
    found = _copy(prefix_qml(ctx) / FOLDER, PRIVATE)
    if found is None and qml is not None:
        found = _copy(qml / FOLDER, "Qt's QML directory")
    return found


def _number(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _differs(built_for: str, have: str) -> bool:
    """Whether Qt changed since the build: the whole version when known, else major.minor."""
    return _number(have)[: len(_number(built_for))] != _number(built_for)


def _names(screens: list[str]) -> str:
    return screens[0] if len(screens) == 1 else f"{', '.join(screens[:-1])} and {screens[-1]}"


def build_commands(ctx: Context, pin: Library, system: bool, private: bool) -> list[str]:
    """The commands that build the pinned commit: for the whole system (root, the owner's
    choice) and/or without root into the private prefix."""
    source = "bigscreen-ui"
    configure = f"cmake -S {source} -B {source}/build -DCMAKE_BUILD_TYPE=RelWithDebInfo -DBUILD_TESTING=OFF"
    lines = [
        f"sudo apt install {BUILD_PACKAGES}",
        f"git clone {pin.url} {source} && git -C {source} checkout {pin.commit}",
    ]
    if system:
        lines += [
            "for the whole system (root):",
            f"  {configure} -DCMAKE_INSTALL_PREFIX=/usr -DKDE_INSTALL_USE_QT_SYS_PATHS=ON",
            f"  cmake --build {source}/build -j4 && sudo cmake --install {source}/build",
        ]
    if private:
        module = prefix_qml(ctx) / FOLDER
        lines += [
            "or for this user only, without root:" if system else "for this user only, without root:",
            f'  {configure} -DCMAKE_INSTALL_PREFIX="{prefix(ctx)}" -DKDE_INSTALL_USE_QT_SYS_PATHS=OFF '
            "-DCMAKE_SKIP_INSTALL_RPATH=ON",
            f"  cmake --build {source}/build -j4 && cmake --install {source}/build",
            f"  printf 'commit={pin.commit}\\nqt=%s\\n' \"$(qtpaths6 --query QT_VERSION)\" "
            f'> "{module}/BUILD-INFO"',
        ]
    return lines


def _block(lines: Iterable[str]) -> str:
    return "".join(f"\n    {line}" for line in lines)


def diagnose(ctx: Context, components: Iterable[Component], found) -> None:
    """Add to `found` (doctor.Findings) what keeps the installed screens that import the module
    from opening, with the commands that fix it. Nothing when no installed screen imports it."""
    pin = ctx.versions.libraries.get(NAME)
    screens = [c.settings_app for c in components if needs(c, ctx)]
    if pin is None or not screens:
        return
    names = _names(screens)
    unaffected = "The services are not affected."
    short = pin.commit[:7]
    have = runtime_qt(ctx)
    if have and _number(have) < _number(pin.qt):
        found.add(
            WARNING,
            NAME,
            f"{names} will not open: KDE Bigscreen UI needs Qt {pin.qt} or newer and this television "
            f"has Qt {have}. {unaffected} Update the system first "
            "(sudo apt update && sudo apt full-upgrade).",
        )
    missing = [package for library, package in FRAMEWORKS.items() if not library_version(ctx, library)[0]]
    qml = qt_qml(ctx)
    if qml is None or not (qml / KIRIGAMI).is_file():
        missing.append("kf6-kirigami")
    if missing:
        found.add(
            WARNING,
            NAME,
            f"{names} will not open: KDE Frameworks parts that KDE Bigscreen UI needs are missing. "
            f"{unaffected} Install them (KDE neon package names):",
            _block([f"sudo apt install {' '.join(missing)}"]),
        )
    else:
        kf = library_version(ctx, "libKF6CoreAddons.so.6")[1]
        if kf and _number(kf) < _number(pin.kf):
            found.add(
                WARNING,
                NAME,
                f"{names} will not open: KDE Bigscreen UI needs KDE Frameworks {pin.kf} or newer and this "
                f"television has {kf}. {unaffected} Update the system first "
                "(sudo apt update && sudo apt full-upgrade).",
            )
    copy = find(ctx, qml)
    if copy is None:
        looked = f"{prefix_qml(ctx)} and {qml}" if qml else str(prefix_qml(ctx))
        found.add(
            WARNING,
            NAME,
            f"{names} will not open: KDE Bigscreen UI ({MODULE}) is not installed (looked in "
            f"{looked}). {unaffected} Install your "
            "distribution's bigscreen-ui package if it has one (KDE neon's user edition has none); "
            f"otherwise build the tested commit {short} ({DOCS}#kde-bigscreen-ui):",
            _block(build_commands(ctx, pin, system=True, private=True)),
        )
        return
    private = copy.where == PRIVATE
    rebuild = (
        "Rebuild it"
        if private
        else "If it is your distribution's package, update the system; if it was built here, rebuild it"
    )
    if have and copy.built_for and _differs(copy.built_for, have):
        found.add(
            WARNING,
            NAME,
            f"{names} may not open: KDE Bigscreen UI in {copy.folder} ({copy.where}) was built for "
            f"Qt {copy.built_for} but this television has Qt {have}; its compiled QML uses Qt's private "
            f"symbols, so it must be rebuilt when Qt changes. {unaffected} {rebuild} at the tested "
            f"commit {short}:",
            _block(build_commands(ctx, pin, system=not private, private=private)),
        )
    elif (copy.version and copy.version != pin.version) or (copy.commit and copy.commit != pin.commit):
        what = f"version {copy.version}" if copy.version != pin.version else f"commit {copy.commit[:7]}"
        found.add(
            WARNING,
            NAME,
            f"KDE Bigscreen UI in {copy.folder} ({copy.where}) is {what}, not the tested {pin.version} "
            f"(commit {short}); {names} may not work as tested. {unaffected} {rebuild} at the tested "
            "commit:",
            _block(build_commands(ctx, pin, system=not private, private=private)),
        )
