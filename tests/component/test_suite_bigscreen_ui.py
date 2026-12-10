"""KDE Bigscreen UI: `doctor` and `install` find it or say how to get it, for the screens that
import it only, and never fail or hold back a service for it (docs/contracts.md, section 13).

Every television here is fake: a private HOME, a stub qtpaths6 whose answer is a fixture folder,
fake shared libraries in a fixture folder, and a fake plugin carrying Qt's metadata note.
"""

import dataclasses
from pathlib import Path

from bigscreen_suite import bigscreen_ui, doctor, install, manage, versions
from bigscreen_suite.components import BY_KEY
from tests.component.suite_support import television

PIN = "ef7d939b8de6485ae2a64a7bce21182cd7991df6"
CLONE = (
    "git clone https://invent.kde.org/libraries/bigscreen-ui.git bigscreen-ui "
    f"&& git -C bigscreen-ui checkout {PIN}"
)
SYSTEM_INSTALL = "cmake --build bigscreen-ui/build -j4 && sudo cmake --install bigscreen-ui/build"
PRIVATE_INSTALL = "cmake --build bigscreen-ui/build -j4 && cmake --install bigscreen-ui/build"
BOTH = "bigscreen-bridge,bigscreen-remote"
FRAMEWORKS = ("libKF6ColorScheme.so.6", "libKF6ConfigCore.so.6", "libKF6CoreAddons.so.6", "libKF6I18n.so.6")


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
    folder = qml / "org/kde/bigscreen/ui"
    folder.mkdir(parents=True)
    (folder / "qmldir").write_text("module org.kde.bigscreen.ui\noptional plugin bigscreenuiplugin\n")
    (folder / "kde-qmlmodule.version").write_text(f"{version}\n")
    plugin(folder, qt)
    if info:
        (folder / "BUILD-INFO").write_text(info)
    return folder


def system(tv, qt: str = "6.12.0", kf: str = "6.32.0", missing: tuple[str, ...] = ()) -> Path:
    """The television's libraries and Qt's QML directory (with Kirigami), fake; returns that
    QML directory, which the stub qtpaths6 reports."""
    libs = tv.root / "lib"
    libs.mkdir()
    library(libs, "libQt6Core.so.6", qt)
    for name in FRAMEWORKS:
        if name not in missing:
            library(libs, name, kf)
    qml = libs / "qt6/qml"
    if "kirigami" not in missing:
        (qml / "org/kde/kirigami").mkdir(parents=True)
        (qml / "org/kde/kirigami/qmldir").write_text("module org.kde.kirigami\n")
    qml.mkdir(parents=True, exist_ok=True)
    tv.ctx.libdirs = (str(tv.root / "no-such-lib"), str(libs))
    tv.ctx.system.environ["STUB_QT_QML"] = str(qml)
    return qml


def pinned(tmp_path, release_server, screens: str = BOTH):
    """A television whose tested set (fake releases) carries the suite's own library pin;
    `screens`: the repositories whose releases' screens import the module."""
    tv = television(tmp_path, release_server)
    tv.ctx.versions = dataclasses.replace(tv.ctx.versions, libraries=versions.packaged().libraries)
    tv.ctx.machine = "x86_64"
    tv.ctx.system.environ["FAKE_SCREEN_IMPORTS"] = screens
    return tv


def installed(tmp_path, release_server, screens: str = BOTH, only: str | None = None):
    """A television with the suite's components installed."""
    tv = pinned(tmp_path, release_server, screens)
    assert install.install(tv.ctx, only, True, None) == 0
    return tv


def warnings(tv) -> list[str]:
    found = doctor.diagnose(tv.ctx)
    return [message for level, subject, message in found if subject == "bigscreen-ui" and level == "warning"]


def prefix_qml(tv) -> Path:
    return tv.ctx.paths.data / "bigscreen-suite/bigscreen-ui/lib/x86_64-linux-gnu/qml"


def test_headless_and_unadopted_installs_are_not_affected(tmp_path, release_server):
    # Releases whose screens do not import the module (all of them today): nothing is asked or
    # said, although this television has neither the module nor Qt.
    tv = installed(tmp_path, release_server, screens="")
    tv.ctx.libdirs = ()
    assert "bigscreen-ui" not in tv.text
    assert not any("qtpaths6" in call for call in tv.calls())
    assert warnings(tv) == []
    assert "bigscreen-ui" not in "\n".join(m for _, _, m in doctor.diagnose(tv.ctx))
    assert not any("qtpaths6" in call for call in tv.calls())


def test_components_without_such_a_screen_are_not_affected(tmp_path, release_server):
    # Glance, Ambient and Assist have no screen that imports it: their install says nothing of it.
    tv = installed(tmp_path, release_server, only="glance,ambient,assist")
    assert "bigscreen-ui" not in tv.text
    assert warnings(tv) == []


def test_missing_module_is_a_warning_with_the_commands_and_fails_nothing(tmp_path, release_server):
    tv = pinned(tmp_path, release_server)
    qml = system(tv)
    assert install.install(tv.ctx, None, True, None) == 0
    # Every service was installed and started as without it.
    assert [line.split()[0] for line in tv.installs()] == [
        "bigscreen-bridge",
        "bigscreen-remote",
        "plasma-glance",
        "plasma-ambient",
        "plasma-assist",
    ]
    assert "--user enable --now bigscreen-remote.service" in tv.calls()
    text = tv.text
    prefix = tv.ctx.paths.data / "bigscreen-suite/bigscreen-ui"
    assert (
        "warning: bigscreen-ui: Bridge Status and Remote Settings will not open: KDE Bigscreen UI "
        f"(org.kde.bigscreen.ui) is not installed (looked in {prefix_qml(tv)} and {qml}). "
        "The services are not affected." in text
    )
    for command in (
        "sudo apt install cmake g++ git gettext kf6-extra-cmake-modules qt6-base-dev",
        CLONE,
        "-DCMAKE_INSTALL_PREFIX=/usr -DKDE_INSTALL_USE_QT_SYS_PATHS=ON",
        SYSTEM_INSTALL,
        f'-DCMAKE_INSTALL_PREFIX="{prefix}" -DKDE_INSTALL_USE_QT_SYS_PATHS=OFF -DCMAKE_SKIP_INSTALL_RPATH=ON',
        PRIVATE_INSTALL,
        f"printf 'commit={PIN}\\nqt=%s\\n' \"$(qtpaths6 --query QT_VERSION)\" > "
        f'"{prefix_qml(tv)}/org/kde/bigscreen/ui/BUILD-INFO"',
        "docs/install.md#kde-bigscreen-ui",
    ):
        assert command in text, command
    # It comes after the summary and before the next steps; the record has no failure.
    assert text.index("plasma-assist: installed") < text.index("warning: bigscreen-ui") < text.index("Next:")
    # doctor: a warning, never a problem, so it alone leaves the exit status at 0.
    found = doctor.diagnose(tv.ctx)
    assert [level for level, subject, _ in found if subject == "bigscreen-ui"] == ["warning"]
    assert not any(level == "problem" and subject == "bigscreen-ui" for level, subject, _ in found)


def test_one_screen_is_named_alone(tmp_path, release_server):
    tv = installed(tmp_path, release_server, screens="bigscreen-remote")
    system(tv)
    assert warnings(tv)[0].startswith("Remote Settings will not open: KDE Bigscreen UI")


def test_present_and_fitting_is_quiet(tmp_path, release_server):
    tv = installed(tmp_path, release_server)
    module(system(tv))
    assert warnings(tv) == []
    module(prefix_qml(tv), info=f"commit={PIN}\nqt=6.12.0\n")
    assert warnings(tv) == []


def test_the_private_prefix_wins_and_one_built_for_another_qt_is_rebuilt(tmp_path, release_server):
    tv = installed(tmp_path, release_server)
    module(system(tv))  # fits, but the prefix comes first on QML_IMPORT_PATH
    folder = module(prefix_qml(tv), qt=(6, 11))
    found = bigscreen_ui.find(tv.ctx, bigscreen_ui.qt_qml(tv.ctx))
    assert (found.folder, found.where, found.version, found.built_for) == (
        folder,
        "the private prefix",
        "0.1.0",
        "6.11",
    )
    (message,) = warnings(tv)
    assert message.startswith(
        f"Bridge Status and Remote Settings may not open: KDE Bigscreen UI in {folder} (the private prefix) "
        "was built for Qt 6.11 but this television has Qt 6.12.0; its compiled QML uses Qt's private "
        "symbols, so it must be rebuilt when Qt changes. The services are not affected. Rebuild it at "
        "the tested commit ef7d939:"
    )
    assert PRIVATE_INSTALL in message and CLONE in message
    assert "sudo cmake --install" not in message


def test_a_patch_release_of_qt_counts_when_the_build_recorded_it(tmp_path, release_server):
    tv = installed(tmp_path, release_server)
    system(tv, qt="6.12.1")
    module(prefix_qml(tv), info=f"commit={PIN}\nqt=6.12.0\n")
    (message,) = warnings(tv)
    assert "was built for Qt 6.12.0 but this television has Qt 6.12.1" in message
    # Without BUILD-INFO only Qt's major and minor version are in the plugin: 6.12 fits 6.12.1.
    (prefix_qml(tv) / "org/kde/bigscreen/ui/BUILD-INFO").unlink()
    assert warnings(tv) == []


def test_a_system_copy_built_for_another_qt(tmp_path, release_server):
    tv = installed(tmp_path, release_server)
    folder = module(system(tv), qt=(6, 11))
    (message,) = warnings(tv)
    assert f"KDE Bigscreen UI in {folder} (Qt's QML directory) was built for Qt 6.11" in message
    assert (
        "If it is your distribution's package, update the system; if it was built here, rebuild it" in message
    )
    assert SYSTEM_INSTALL in message
    assert "without root" not in message


def test_a_plugin_whose_qt_cannot_be_read_is_not_guessed(tmp_path, release_server):
    tv = installed(tmp_path, release_server)
    module(system(tv), qt=None)
    assert warnings(tv) == []


def test_another_version_or_commit_than_the_pin(tmp_path, release_server):
    tv = installed(tmp_path, release_server)
    qml = system(tv)
    module(qml, version="0.0.9")
    (message,) = warnings(tv)
    assert "(Qt's QML directory) is version 0.0.9, not the tested 0.1.0 (commit ef7d939)" in message
    assert SYSTEM_INSTALL in message
    module(prefix_qml(tv), info="commit=b5ad9c098a684b8bec23dd79a807532c4c49af2b\nqt=6.12.0\n")
    (message,) = warnings(tv)
    assert "(the private prefix) is commit b5ad9c0, not the tested 0.1.0 (commit ef7d939)" in message
    assert PRIVATE_INSTALL in message


def test_missing_or_old_kde_frameworks(tmp_path, release_server):
    tv = installed(tmp_path, release_server)
    module(system(tv, missing=("libKF6I18n.so.6", "kirigami")))
    (message,) = warnings(tv)
    assert "KDE Frameworks parts that KDE Bigscreen UI needs are missing" in message
    assert message.endswith("\n    sudo apt install kf6-ki18n kf6-kirigami")


def test_old_kde_frameworks_and_old_qt(tmp_path, release_server):
    tv = installed(tmp_path, release_server)
    module(system(tv, qt="6.10.2", kf="6.13.0"), qt=None)
    messages = warnings(tv)
    assert "needs Qt 6.11.0 or newer and this television has Qt 6.10.2" in messages[0]
    assert "needs KDE Frameworks 6.14.0 or newer and this television has 6.13.0" in messages[1]
    assert all("sudo apt update && sudo apt full-upgrade" in m for m in messages)


def test_without_qtpaths6_the_libdirs_qml_folder_is_used(tmp_path, release_server):
    tv = installed(tmp_path, release_server)
    qml = system(tv)
    del tv.ctx.system.environ["STUB_QT_QML"]
    assert bigscreen_ui.qt_qml(tv.ctx) == qml
    module(qml)
    assert warnings(tv) == []
    tv.ctx.libdirs = ()
    assert bigscreen_ui.qt_qml(tv.ctx) is None
    (message,) = [m for m in warnings(tv) if "is not installed" in m]
    assert f"(looked in {prefix_qml(tv)}). The services" in message


def test_a_rolled_back_release_needs_nothing(tmp_path, release_server):
    # The screen declares the need by its import: a release without it, installed later, does not.
    tv = installed(tmp_path, release_server)
    system(tv)
    assert warnings(tv)
    for key in ("bridge", "remote"):
        for qml in BY_KEY[key].screen_folder(tv.ctx.paths).rglob("*.qml"):
            qml.write_text("import QtQuick\n// import org.kde.bigscreen.ui as BigscreenUI\n")
    assert warnings(tv) == []


def test_the_pin_is_needed_to_say_anything(tmp_path, release_server):
    tv = installed(tmp_path, release_server)
    system(tv)
    tv.ctx.versions = type(tv.ctx.versions)(tv.ctx.versions.organization, tv.ctx.versions.repositories)
    assert warnings(tv) == []


def test_uninstall_keeps_the_owners_private_build(tmp_path, release_server):
    tv = installed(tmp_path, release_server)
    folder = module(prefix_qml(tv))
    tv.ctx.paths.current.parent.mkdir(parents=True, exist_ok=True)
    tv.ctx.paths.current.symlink_to(tv.ctx.paths.releases)
    (tv.ctx.paths.suite / "stray").write_text("")
    tv.lines.clear()
    assert manage.uninstall(tv.ctx, None) == 0
    assert (folder / "qmldir").exists()
    assert sorted(p.name for p in tv.ctx.paths.suite.iterdir()) == ["bigscreen-ui"]
    prefix = tv.ctx.paths.suite / "bigscreen-ui"
    assert f"kept your build of KDE Bigscreen UI\n  in {prefix}; remove it yourself" in tv.text
    assert f"rm -rf {prefix}" in tv.text
