"""KDE Bigscreen UI (`org.kde.bigscreen.ui`): which installed screens need it, whether this
television has a copy that fits, and the commands that get one.

Only reads: files, and `qtpaths --query`. The suite never builds, downloads or installs the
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

from . import probe
from .components import Component
from .context import Context, library_version, runtime_qt
from .findings import WARNING, block
from .versions import VERSION, Library

NAME = "bigscreen-ui"
MODULE = "org.kde.bigscreen.ui"
FOLDER = Path("org/kde/bigscreen/ui")
PRIVATE = "the private prefix"
DOCS = "https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/blob/main/docs/install.md"
IMPORT = re.compile(r"^\s*import\s+org\.kde\.bigscreen\.ui\b", re.MULTILINE)
# What the module needs from KDE Frameworks at run time, and the capability of each.
FRAMEWORKS = {
    "libKF6ColorScheme.so.6": "kf6-kcolorscheme",
    "libKF6ConfigCore.so.6": "kf6-kconfig",
    "libKF6CoreAddons.so.6": "kf6-kcoreaddons",
    "libKF6I18n.so.6": "kf6-ki18n",
}
KIRIGAMI = "org/kde/kirigami/qmldir"
KIRIGAMI_PACKAGE = "kf6-kirigami"
BUILD = (
    "cmake",
    "cxx-compiler",
    "git",
    "gettext",
    "extra-cmake-modules",
    "qt6-base-dev",
    "qt6-declarative-dev",
    "kf6-kirigami-dev",
    "kf6-ki18n-dev",
    "kf6-kcolorscheme-dev",
    "kf6-kcoreaddons-dev",
)


@dataclass(frozen=True)
class Found:
    """A copy of the module: where, which version, and the Qt it was built for ("" unknown)."""

    folder: Path
    where: str  # "the private prefix", "Qt's QML directory" or "a QML import folder"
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


def prefix_qml(ctx: Context, host: probe.Host | None = None) -> Path:
    """The private prefix's QML directory: the one a build there left (lib/<triplet>/qml,
    lib64/qml or lib/qml), else the one a build made on this system will use."""
    for folder in (host or ctx.host()).private_qml():
        if (Path(folder) / FOLDER).is_dir():
            return Path(folder)
    return prefix(ctx) / (probe.value(ctx.facts(), "libraries.install_libdir") or "lib") / "qml"


def qt_qml(ctx: Context, host: probe.Host | None = None) -> Path | None:
    """Qt's own QML directory: what Qt 6's `qtpaths` says, else the first `<libdir>/qt6/qml`."""
    host = host or ctx.host()
    said = host.qt_queries()[0].get("QT_INSTALL_QML", "")
    if said.startswith("/"):
        return Path(said)
    return next((Path(folder) for folder in host.qt_folders("QT_INSTALL_QML", "qml")), None)


def _copy(host: probe.Host, folder: Path, where: str) -> Found | None:
    if not host.exists(f"{folder}/qmldir"):
        return None
    version = host.line(f"{folder}/kde-qmlmodule.version")
    lines = (host.text(f"{folder}/BUILD-INFO") or "").splitlines()
    info = dict(line.split("=", 1) for line in lines if "=" in line)
    built_for = info.get("qt", "")
    if not VERSION.fullmatch(built_for):
        plugins = [name for name in host.list(str(folder)) if re.fullmatch(r"lib.*plugin\.so", name)]
        notes = (probe.qt_built_for(host.data(f"{folder}/{name}")) for name in plugins)
        built_for = next(filter(None, notes), "")
    version = version if VERSION.fullmatch(version) else ""
    return Found(folder, where, version, built_for, info.get("commit", ""))


def find(ctx: Context, qml: Path | None, host: probe.Host | None = None) -> Found | None:
    """The copy a screen loads: the private prefix's first, then the one in Qt's QML directory
    `qml` (qt_qml), then one in another folder QML_IMPORT_PATH names; None when there is none."""
    host = host or ctx.host()
    places = [(prefix_qml(ctx, host), PRIVATE)]
    if qml is not None:
        places.append((qml, "Qt's QML directory"))
    places += [(Path(folder), "a QML import folder") for folder in host.qml_folders()]
    copies = (_copy(host, folder / FOLDER, where) for folder, where in places)
    return next(filter(None, copies), None)


def _number(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _differs(built_for: str, have: str) -> bool:
    """Whether Qt changed since the build: as much of the version as both say."""
    return any(one != other for one, other in zip(_number(built_for), _number(have), strict=False))


def _names(screens: list[str]) -> str:
    return screens[0] if len(screens) == 1 else f"{', '.join(screens[:-1])} and {screens[-1]}"


def _qtpaths(host: probe.Host) -> str:
    """How this system's Qt 6 `qtpaths` is called."""
    program = host.qt_queries()[1]
    name = program.rsplit("/", 1)[-1]
    return name if host.which(name) == program and program else program or "qtpaths6"


def build_commands(ctx: Context, host: probe.Host, pin: Library, system: bool, private: bool) -> list[str]:
    """The commands that build the pinned commit: for the whole system (root, the owner's
    choice) and/or without root into the private prefix."""
    source = "bigscreen-ui"
    guide = ctx.guide()
    configure = f"cmake -S {source} -B {source}/build -DCMAKE_BUILD_TYPE=RelWithDebInfo -DBUILD_TESTING=OFF"
    lines = [
        *guide.packages(BUILD),
        f"git clone {pin.url} {source} && git -C {source} checkout {pin.commit}",
    ]
    if system and not guide.usr_writable:
        # Nothing is built into the /usr of a system that is an image: the private prefix does.
        system, private = False, True
    if system:
        lines += [
            "for the whole system (root):",
            f"  {configure} -DCMAKE_INSTALL_PREFIX=/usr -DKDE_INSTALL_USE_QT_SYS_PATHS=ON",
            f"  cmake --build {source}/build -j4 && {guide.root(f'cmake --install {source}/build')}",
        ]
    if private:
        qml = prefix_qml(ctx, host)
        # KDE's build files choose lib/<triplet>, lib64 or lib by distribution; the folder these
        # commands and the launchers agree on is named, unless it is the one Debian's choice makes.
        libdir = qml.parent.relative_to(prefix(ctx))
        named = f" -DKDE_INSTALL_LIBDIR={libdir} -DKDE_INSTALL_QMLDIR={libdir}/qml"
        named = "" if libdir.parts[1:] else named
        lines += [
            "or for this user only, without root:" if system else "for this user only, without root:",
            f'  {configure} -DCMAKE_INSTALL_PREFIX="{prefix(ctx)}" -DKDE_INSTALL_USE_QT_SYS_PATHS=OFF '
            f"-DCMAKE_SKIP_INSTALL_RPATH=ON{named}",
            f"  cmake --build {source}/build -j4 && cmake --install {source}/build",
            f"  printf 'commit={pin.commit}\\nqt=%s\\n' \"$({_qtpaths(host)} --query QT_VERSION)\" "
            f'> "{qml / FOLDER}/BUILD-INFO"',
        ]
    return lines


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
    host = ctx.host()
    have = runtime_qt(ctx, host)
    if have and _number(have) < _number(pin.qt):
        found.add(
            WARNING,
            NAME,
            f"{names} will not open: KDE Bigscreen UI needs Qt {pin.qt} or newer and this television "
            f"has Qt {have}. {unaffected} Update the system first "
            f"({ctx.guide().update()}).",
            code="bigscreen-ui.qt-too-old",
            found=have,
            wanted=pin.qt,
            kind="system-update",
            fix=[ctx.guide().update()],
        )
    missing = [name for library, name in FRAMEWORKS.items() if not library_version(host, library)[0]]
    qml = qt_qml(ctx, host)
    if not any(host.exists(f"{folder}/{KIRIGAMI}") for folder in [*filter(None, [qml]), *host.qml_folders()]):
        missing.append(KIRIGAMI_PACKAGE)
    if missing:
        names_of = " (KDE neon package names)" if ctx.guide().neon else ""
        fix = ctx.guide().packages(missing)
        found.add(
            WARNING,
            NAME,
            f"{names} will not open: KDE Frameworks parts that KDE Bigscreen UI needs are missing. "
            f"{unaffected} Install them{names_of}:",
            block(fix),
            code="bigscreen-ui.frameworks-missing",
            kind="package",
            fix=fix,
        )
    else:
        kf = library_version(host, "libKF6CoreAddons.so.6")[1]
        if kf and _number(kf) < _number(pin.kf):
            found.add(
                WARNING,
                NAME,
                f"{names} will not open: KDE Bigscreen UI needs KDE Frameworks {pin.kf} or newer and this "
                f"television has {kf}. {unaffected} Update the system first "
                f"({ctx.guide().update()}).",
                code="bigscreen-ui.frameworks-too-old",
                found=kf,
                wanted=pin.kf,
                kind="system-update",
                fix=[ctx.guide().update()],
            )
    copy = find(ctx, qml, host)
    if copy is None:
        packaged = ctx.guide().named([NAME])
        if packaged:
            fix = ctx.guide().packages([NAME])
            get = f"Install your distribution's package (without one, build it: {DOCS}#kde-bigscreen-ui):"
        else:
            fix = build_commands(ctx, host, pin, system=True, private=True)
            get = (
                "Install your distribution's bigscreen-ui package if it has one (KDE neon's user edition "
                f"has none); otherwise build the tested commit {short} ({DOCS}#kde-bigscreen-ui):"
            )
        looked = " and ".join(str(folder) for folder in (prefix_qml(ctx, host), qml) if folder)
        found.add(
            WARNING,
            NAME,
            f"{names} will not open: KDE Bigscreen UI ({MODULE}) is not installed (looked in "
            f"{looked}). {unaffected} {get}",
            block(fix),
            code="bigscreen-ui.missing",
            kind="package" if packaged else "build",
            fix=fix,
        )
        return
    private = copy.where == PRIVATE
    rebuild = (
        "Rebuild it"
        if private
        else "If it is your distribution's package, update the system; if it was built here, rebuild it"
    )
    fix = build_commands(ctx, host, pin, system=not private, private=private)
    if have and copy.built_for and _differs(copy.built_for, have):
        found.add(
            WARNING,
            NAME,
            f"{names} may not open: KDE Bigscreen UI in {copy.folder} ({copy.where}) was built for "
            f"Qt {copy.built_for} but this television has Qt {have}; its compiled QML uses Qt's private "
            f"symbols, so it must be rebuilt when Qt changes. {unaffected} {rebuild} at the tested "
            f"commit {short}:",
            block(fix),
            code="bigscreen-ui.qt-changed",
            found=copy.built_for,
            wanted=have,
            kind="build",
            fix=fix,
        )
    elif (copy.version and copy.version != pin.version) or (copy.commit and copy.commit != pin.commit):
        what = f"version {copy.version}" if copy.version != pin.version else f"commit {copy.commit[:7]}"
        found.add(
            WARNING,
            NAME,
            f"KDE Bigscreen UI in {copy.folder} ({copy.where}) is {what}, not the tested {pin.version} "
            f"(commit {short}); {names} may not work as tested. {unaffected} {rebuild} at the tested "
            "commit:",
            block(fix),
            code="bigscreen-ui.not-tested-version",
            found=what,
            wanted=pin.version,
            kind="build",
            fix=fix,
        )
