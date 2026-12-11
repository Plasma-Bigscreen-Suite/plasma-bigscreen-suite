"""A television's KDE Bigscreen UI, Qt and KDE Frameworks, fake: shared libraries that are empty
files with the television's names and links, a Qt QML directory with Kirigami's qmldir, and the
module with a stand-in plugin that carries Qt's metadata note as the real one does."""

from __future__ import annotations

from pathlib import Path

PIN = "ef7d939b8de6485ae2a64a7bce21182cd7991df6"
FRAMEWORKS = ("libKF6ColorScheme.so.6", "libKF6ConfigCore.so.6", "libKF6CoreAddons.so.6", "libKF6I18n.so.6")
LIBRARY = f"""
[libraries.bigscreen-ui]
url = "https://invent.kde.org/libraries/bigscreen-ui.git"
commit = "{PIN}"
version = "0.1.0"
minimum = {{ qt = "6.11.0", kf = "6.14.0" }}
tested = {{ qt = "6.12.0", kf = "6.32.0", plasma_bigscreen = "6.8.4", architectures = ["x86_64"] }}
"""


def library(folder: Path, name: str, version: str) -> None:
    """libX.so.6 pointing at libX.so.<version>, as on the television."""
    real = f"{name.rsplit('.', 1)[0]}.{version}"
    (folder / real).touch()
    (folder / name).symlink_to(real)


def plugin(folder: Path, qt: tuple[int, int] | None) -> None:
    """A stand-in for libbigscreenuiplugin.so: an ELF start and, unless None, Qt's metadata note
    (owner "qt-project!", then metadata version, Qt major, Qt minor) as the real one carries."""
    note = b"" if qt is None else b"\x0c\x00\x00\x00n\x00\x00\x00\x01Qtqt-project!\x00" + bytes([1, *qt, 1])
    (folder / "libbigscreenuiplugin.so").write_bytes(b"\x7fELF" + b"\0" * 600 + note + b"\0" * 64)


def module(qml: Path, version: str = "0.1.0", qt: tuple[int, int] | None = (6, 12), info: str = "") -> Path:
    """The module in the QML directory `qml`; returns its folder."""
    folder = qml / "org/kde/bigscreen/ui"
    folder.mkdir(parents=True)
    (folder / "qmldir").write_text("module org.kde.bigscreen.ui\noptional plugin bigscreenuiplugin\n")
    (folder / "kde-qmlmodule.version").write_text(f"{version}\n")
    plugin(folder, qt)
    if info:
        (folder / "BUILD-INFO").write_text(info)
    return folder


def system(
    root: Path, qt: str = "6.12.0", kf: str = "6.32.0", missing: tuple[str, ...] = ()
) -> tuple[Path, Path]:
    """The libraries folder and Qt's QML directory (with Kirigami unless `missing` names it)
    under `root`: (libdir, qml)."""
    libs = root / "lib"
    libs.mkdir(parents=True)
    library(libs, "libQt6Core.so.6", qt)
    for name in FRAMEWORKS:
        if name not in missing:
            library(libs, name, kf)
    qml = libs / "qt6/qml"
    qml.mkdir(parents=True)
    if "kirigami" not in missing:
        (qml / "org/kde/kirigami").mkdir(parents=True)
        (qml / "org/kde/kirigami/qmldir").write_text("module org.kde.kirigami\n")
    return libs, qml
