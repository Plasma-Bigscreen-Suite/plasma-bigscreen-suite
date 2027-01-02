"""Small file trees that stand for whole systems, read by the probe under BIGSCREEN_PROBE_ROOT.

Each function builds one system in an empty folder and returns the environment a probe is started
with there. The probe never runs a program under that root, so `Asked` stands for the live system:
the same files, and the tree's tools answer. Libraries and programs are real, minimal ELF files made
here (`elf`): a header, a dynamic section and version tables, no code. Tools are shell scripts that
answer as the real ones.
`neon` agrees with a probe report made on a television with KDE neon 24.04; those of the others
follow each system's published packages.
"""

from __future__ import annotations

import contextlib
import socket
import struct
import tempfile
import threading
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path

from bigscreen_suite import probe

X86, ARM = 62, 183
GLIBC = "/lib64/ld-linux-x86-64.so.2"
MUSL = "/lib/ld-musl-x86_64.so.1"
FRAMEWORKS = ("libKF6ColorScheme.so.6", "libKF6ConfigCore.so.6", "libKF6CoreAddons.so.6", "libKF6I18n.so.6")
SHELL = "org.kde.plasma.bigscreen"
UI_COMMIT = "ef7d939b8de6485ae2a64a7bce21182cd7991df6"


def elf(
    machine: int = X86,
    bits: int = 64,
    order: str = "<",
    interpreter: str = "",
    needed: Sequence[str] = (),
    soname: str = "",
    runpath: str = "",
    old_rpath: bool = False,
    defines: Sequence[str] = (),
    requires: Mapping[str, Sequence[str]] | None = None,
    tail: bytes = b"",
) -> bytes:
    """A minimal ELF file whose addresses are its file offsets."""
    wide = bits == 64
    word = "Q" if wide else "I"
    names = bytearray(b"\0")

    def name(text: str) -> int:
        at = len(names)
        names.extend(text.encode() + b"\0")
        return at

    entries = [(1, name(n)) for n in needed]
    if soname:
        entries.append((14, name(soname)))
    if runpath:
        entries.append((15 if old_rpath else 29, name(runpath)))
    versions = ["base", *defines] if defines else []
    given = b""
    for index, text in enumerate(versions):
        more = 28 if index + 1 < len(versions) else 0
        given += struct.pack(order + "HHHHIII", 1, 1 if index == 0 else 0, index + 1, 1, 0, 20, more)
        given += struct.pack(order + "II", name(text), 0)
    wanted = b""
    libraries = list((requires or {}).items())
    for index, (library, texts) in enumerate(libraries):
        size = 16 + 16 * len(texts)
        more = size if index + 1 < len(libraries) else 0
        wanted += struct.pack(order + "HHIII", 1, len(texts), name(library), 16, more)
        for at, text in enumerate(texts):
            wanted += struct.pack(order + "IHHII", 0, 0, 2, name(text), 16 if at + 1 < len(texts) else 0)

    head, entry, step = (64, 56, 16) if wide else (52, 32, 8)
    count = 3
    start = head + count * entry
    program = interpreter.encode() + b"\0" if interpreter else b""
    dynamic_at = start + len(program)
    tags = len(entries) + 1 + 2 * bool(given) + 2 * bool(wanted) + 1
    names_at = dynamic_at + tags * step
    given_at = names_at + len(names)
    wanted_at = given_at + len(given)
    entries.append((5, names_at))
    if given:
        entries += [(0x6FFFFFFC, given_at), (0x6FFFFFFD, len(versions))]
    if wanted:
        entries += [(0x6FFFFFFE, wanted_at), (0x6FFFFFFF, len(libraries))]
    entries.append((0, 0))
    dynamic = b"".join(struct.pack(order + ("qQ" if wide else "iI"), *pair) for pair in entries)
    total = wanted_at + len(wanted) + len(tail)

    def segment(kind: int, at: int, size: int) -> bytes:
        if wide:
            return struct.pack(order + "IIQQQQQQ", kind, 4, at, at, at, size, size, 1)
        return struct.pack(order + "IIIIIIII", kind, at, at, at, size, size, 4, 1)

    identity = b"\x7fELF" + bytes([bits // 32, 1 if order == "<" else 2, 1]) + bytes(9)
    header = identity + struct.pack(
        order + "HHI" + word * 3 + "IHHHHHH", 3, machine, 1, 0, head, 0, 0, head, entry, count, 0, 0, 0
    )
    segments = segment(1, 0, total)
    segments += segment(3, start, len(program)) if interpreter else segment(0, 0, 0)
    segments += segment(2, dynamic_at, len(dynamic))
    return header + segments + program + dynamic + bytes(names) + given + wanted + tail


def qt_note(major: int = 6, minor: int = 12) -> bytes:
    """Qt's metadata note, as every Qt and QML plugin carries it."""
    return b"\x0c\0\0\0n\0\0\0\x01Qtqt-project!\0" + bytes([1, major, minor, 1])


def loader_cache(paths: Sequence[str], order: str = "<", old: bool = False) -> bytes:
    """glibc's /etc/ld.so.cache naming these libraries; `old`: after an old-format part."""
    texts = b""
    rows = b""
    start = 48 + 24 * len(paths)
    for path in paths:
        key = start + len(texts)
        texts += path.rsplit("/", 1)[-1].encode() + b"\0"
        rows += struct.pack(order + "iIIIQ", 0x303, key, start + len(texts), 0, 0)
        texts += path.encode() + b"\0"
    flags = 2 if order == "<" else 3
    head = (
        b"glibc-ld.so.cache1.1"
        + struct.pack(order + "II", len(paths), len(texts))
        + bytes([flags])
        + bytes(19)
    )
    return (b"ld.so-1.7.0\0" + bytes(4) if old else b"") + head + rows + texts


class Asked(probe.Host):
    """The tree as if it were the running system: its tools are asked."""

    def command(self, program: str) -> str:
        return self.at(program)


def report(environ: Mapping[str, str], only: str | None = None) -> dict:
    return probe.report(environ, only, make=Asked)


class Tree:
    """A folder that is a system's /."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def at(self, path: str) -> Path:
        return self.root / path.lstrip("/")

    def folder(self, *paths: str) -> None:
        for path in paths:
            self.at(path).mkdir(parents=True, exist_ok=True)

    def file(self, path: str, content: str | bytes = "", mode: int = 0o644) -> None:
        self.folder(path.rpartition("/")[0])
        self.at(path).write_bytes(content.encode() if isinstance(content, str) else content)
        self.at(path).chmod(mode)

    def link(self, path: str, target: str) -> None:
        self.folder(path.rpartition("/")[0])
        self.at(path).symlink_to(target)

    def remove(self, path: str) -> None:
        self.at(path).unlink()

    def tool(self, path: str, answers: Mapping[str, str] | None = None) -> None:
        """A program that answers these command lines, and fails for any other."""
        lines = ["#!/bin/sh", 'case "$*" in']
        for arguments, answer in (answers or {}).items():
            lines += [f'"{arguments}") printf "%s\\n" {_quoted(answer)}; exit 0;;']
        self.file(path, "\n".join([*lines, "esac", "exit 1", ""]), 0o755)

    def tools(self, folder: str, *names: str) -> None:
        for name in names:
            self.tool(f"{folder}/{name}")

    def library(self, folder: str, name: str, version: str = "", **content) -> None:
        """libX.so.6 leading to libX.so.<version>, as packages install it."""
        real = f"{name.rsplit('.', 1)[0]}.{version}" if version else name
        self.file(f"{folder}/{real}", elf(soname=name, **content), 0o755)
        if version:
            self.link(f"{folder}/{name}", real)

    def process(self, pid: int, name: str, environ: Mapping[str, str] | None = None) -> None:
        self.file(f"/proc/{pid}/comm", name[:15] + "\n")
        self.file(f"/proc/{pid}/environ", "".join(f"{k}={v}\0" for k, v in (environ or {}).items()))


def _quoted(text: str) -> str:
    return "'" + text.replace("'", "'\\''") + "'"


@contextlib.contextmanager
def session_bus(
    tree: Tree, path: str = "/run/user/1000/bus", answer: bytes = b"OK 0123\r\n"
) -> Iterator[None]:
    """A socket that greets as a D-Bus daemon does. The tree's path must be short (108 bytes)."""
    tree.folder(path.rpartition("/")[0])
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
        server.bind(str(tree.at(path)))
        server.listen()

        def serve() -> None:
            while True:
                try:
                    client = server.accept()[0]
                except OSError:
                    return
                with client, contextlib.suppress(OSError):
                    client.recv(100)
                    client.sendall(answer)

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        try:
            yield
        finally:
            with contextlib.suppress(OSError):
                server.shutdown(socket.SHUT_RDWR)
            server.close()
            tree.remove(path)


def environment(tree: Tree, path: str = "/usr/local/bin:/usr/bin:/bin", **more: str) -> dict[str, str]:
    """What a login of the person `tv` has."""
    tree.folder("/home/tv")
    return {
        "BIGSCREEN_PROBE_ROOT": str(tree.root),
        "HOME": "/home/tv",
        "USER": "tv",
        "PATH": path,
        "XDG_RUNTIME_DIR": "/run/user/1000",
        "BIGSCREEN_REMOTE_GROUPS": "tv input",
        **more,
    }


MARKERS = {"PLASMA_PLATFORM": "mediacenter", "PLASMA_DEFAULT_SHELL": SHELL}


def running(tree: Tree) -> dict[str, str]:
    """A live Bigscreen session's variables, its Wayland socket and its shell."""
    session = {
        **MARKERS,
        "WAYLAND_DISPLAY": "wayland-1",
        "XDG_RUNTIME_DIR": "/run/user/1000",
        "DESKTOP_SESSION": "/usr/share/wayland-sessions/plasma-bigscreen-wayland.desktop",
        "XDG_SESSION_ID": "2",
    }
    tree.file("/run/user/1000/wayland-1")
    tree.process(900, "plasmashell", session)
    return session


def systemd(tree: Tree, session: Mapping[str, str] | None = None) -> None:
    """systemd as PID 1, with a user manager that has the session's variables."""
    tree.folder("/run/systemd/system", "/run/systemd/seats")
    tree.file("/usr/lib/systemd/user/plasma-workspace.target")
    environ = {"HOME": "/home/tv", "XDG_RUNTIME_DIR": "/run/user/1000", **(session or {})}
    tree.tool(
        "/usr/bin/systemctl",
        {
            "--user show-environment": "\n".join(f"{k}={v}" for k, v in environ.items()),
            "--user is-active graphical-session.target": "active" if session else "inactive",
        },
    )


def bigscreen(tree: Tree, prefix: str = "/usr", version: str = "6.8.4") -> None:
    """The files that make an installed Plasma Bigscreen."""
    tree.file(
        f"{prefix}/share/wayland-sessions/plasma-bigscreen-wayland.desktop",
        "# the session\n[Desktop Entry]\nType=Application\n"
        f"Exec={prefix}/bin/plasma-bigscreen-wayland --arg\nTryExec={prefix}/bin/plasma-bigscreen-wayland\n"
        f"X-KDE-PluginInfo-Version={version}\n[Other]\nExec=no\n",
    )
    tree.tool(f"{prefix}/bin/plasma-bigscreen-wayland")
    # The shell package says 0.1 in every release.
    tree.file(f"{prefix}/share/plasma/shells/{SHELL}/metadata.json", '{"KPlugin": {"Version": "0.1"}}')


def module(tree: Tree, qml: str, uri: str, version: str = "", note: bytes = b"") -> None:
    folder = f"{qml}/{uri.replace('.', '/')}"
    tree.file(f"{folder}/qmldir", f"module {uri}\n")
    if version:
        tree.file(f"{folder}/kde-qmlmodule.version", f"{version}\n")
    if note:
        tree.file(f"{folder}/lib{uri.replace('.', '')}plugin.so", elf(tail=note), 0o755)


def desktop(
    tree: Tree,
    libs: str,
    qml: str,
    bin: str = "/usr/bin",
    qt: str = "6.12.0",
    kf: str = "6.32.0",
    plasma: str = "6.8.4",
    tag: str = "Qt_6_PRIVATE_API",
    loader: str = GLIBC,
    machine: int = X86,
) -> None:
    """Qt, KDE Frameworks and Plasma in one library folder."""
    tree.library(libs, "libQt6Core.so.6", qt, machine=machine, defines=["Qt_6", "Qt_6.11", "Qt_6.12", tag])
    tree.library(libs, "libQt6WaylandClient.so.6", qt, machine=machine)
    for name in FRAMEWORKS:
        tree.library(libs, name, kf, machine=machine)
    for name in ("libkworkspace6.so.6", "libkwin.so.6", "libLayerShellQtInterface.so.6"):
        tree.library(libs, name, plasma, machine=machine)
    tree.library(libs, "libstdc++.so.6", "6.0.33", defines=["GLIBCXX_3.4", "GLIBCXX_3.4.33"], machine=machine)
    tree.library(libs, "libei.so.1", "1.6.0", machine=machine)
    tree.library(libs, "libpulse-simple.so.0", "0.1.1", machine=machine)
    tree.library(libs, "libcec.so.6", "6.0.2", machine=machine)
    for name in ("plasmashell", "kwin_wayland"):
        tree.file(f"{bin}/{name}", elf(machine, interpreter=loader, needed=["libQt6Core.so.6"]), 0o755)
    # Qt's own modules carry no version, and LayerShellQt's plugin no note of its Qt.
    note = qt_note(6, int(qt.split(".")[1]))
    for uri in ("QtMultimedia", "QtQuick"):
        module(tree, qml, uri, note=note)
    module(tree, qml, "org.kde.kirigami", kf, note)
    module(tree, qml, "org.kde.layershell", plasma)
    module(tree, qml, "org.kde.bigscreen", plasma, note)
    module(tree, qml, "org.kde.bigscreen.ui", "0.1.0", qt_note())


def qtpaths(tree: Tree, path: str, qml: str, libs: str, prefix: str = "/usr", qt: str = "6.12.0") -> None:
    plugins, bins = qml.replace("/qml", "/plugins"), f"{prefix}/lib/qt6/bin"
    tree.folder(plugins)
    answer = {
        "QT_INSTALL_PREFIX": prefix,
        "QT_INSTALL_LIBS": libs,
        "QT_INSTALL_PLUGINS": plugins,
        "QT_INSTALL_QML": qml,
        "QT_INSTALL_BINS": bins,
        "QT_VERSION": qt,
    }
    tree.tool(path, {"--query": "\n".join(f"{k}:{v}" for k, v in answer.items())})


def python(tree: Tree, version: str, loader: str, path: str = "", stdlib: str = "", **content) -> None:
    """python3, its standard library, its headers and a module compiled for it."""
    real = path or f"/usr/bin/python{version}"
    stdlib = stdlib or f"/usr/lib/python{version}"
    tree.file(real, elf(interpreter=loader, **content), 0o755)
    if not path:
        tree.link("/usr/bin/python3", f"python{version}")
    for name in ("venv", "ensurepip"):
        tree.folder(f"{stdlib}/{name}")
    gone = tuple(int(n) for n in version.split(".")) >= (3, 15)
    tree.file(f"{stdlib}/typing.py", "" if gone else "def no_type_check_decorator(decorator):\n    pass\n")
    for header in (f"python{version}/Python.h", "stdio.h", "linux/input.h"):
        tree.file(f"/usr/include/{header}")
    tree.file(f"{stdlib}/EXTERNALLY-MANAGED")


def tools(
    tree: Tree, *leave: str, pipewire: str = "1.6.0", flatpak: str = "1.16.1", arch: str = "x86_64"
) -> None:
    """The programs the components call, without the ones named in `leave`."""
    names = [
        *(
            "busctl",
            "gdbus",
            "dbus-send",
            "qdbus6",
            "qml6",
            "kscreen-doctor",
            "wpctl",
            "pw-dump",
            "pw-record",
        ),
        *("pw-play", "pactl", "mpv", "ffmpeg", "cec-client", "cmake", "cc", "c++", "git", "sudo"),
    ]
    tree.tools("/usr/bin", *(name for name in names if name not in leave))
    if "pipewire" not in leave:
        tree.tool("/usr/bin/pipewire", {"--version": f"pipewire\nCompiled with libpipewire {pipewire}"})
    if "flatpak" not in leave:
        tree.folder("/home/tv/.local/share/flatpak/repo")
        flathub = "flathub\thttps://dl.flathub.org/repo/"
        tree.tool(
            "/usr/bin/flatpak",
            {
                "--version": f"Flatpak {flatpak}",
                "--default-arch": arch,
                "remotes --columns=name,url": flathub,
                "remotes --user --columns=name,url": flathub,
            },
        )


def devices(tree: Tree) -> None:
    """A graphics device, /dev/uinput, an input device, sound, and a CEC adapter on USB."""
    for path in ("/dev/dri/renderD128", "/dev/uinput", "/dev/input/event0", "/dev/ttyACM0"):
        tree.file(path, "", 0o660)
    tree.file("/sys/bus/usb/devices/1-1/idVendor", "2548\n")
    tree.file("/sys/bus/usb/devices/1-1/idProduct", "1002\n")
    for path in ("/run/user/1000/pipewire-0", "/run/user/1000/pulse/native"):
        tree.file(path)
    tree.file("/etc/group", "root:x:0:\ntv:x:1000:\ninput:x:104:tv\nbroken\nodd:x:y:\n")


def portals(tree: Tree) -> None:
    tree.file("/usr/share/dbus-1/services/org.freedesktop.portal.Desktop.service")
    tree.file(
        "/usr/share/xdg-desktop-portal/portals/kde.portal",
        "[portal]\nInterfaces=org.freedesktop.impl.portal.RemoteDesktop;org.freedesktop.impl.portal.ScreenCast;"
        "org.freedesktop.impl.portal.Inhibit;\n",
    )
    tree.file("/usr/share/xdg-desktop-portal/portals/README")


def os_release(tree: Tree, **fields: str) -> None:
    tree.file("/etc/os-release", "# made for a test\n" + "".join(f'{k}="{v}"\n' for k, v in fields.items()))


def neon(root: Path) -> dict[str, str]:
    """KDE neon 24.04 with a Bigscreen session, as the television has it."""
    tree = Tree(root)
    libs = "/usr/lib/x86_64-linux-gnu"
    tree.folder(libs, "/usr/lib64")
    tree.link("/lib", "usr/lib")
    tree.link("/lib64", "usr/lib64")
    tree.link("/bin", "usr/bin")
    tree.library(libs, "libc.so.6", defines=["GLIBC_2.2.5", "GLIBC_2.39", "GLIBC_PRIVATE"])
    tree.file(f"{libs}/ld-linux-x86-64.so.2", elf(soname="ld-linux-x86-64.so.2"), 0o755)
    tree.link("/usr/lib64/ld-linux-x86-64.so.2", "../lib/x86_64-linux-gnu/ld-linux-x86-64.so.2")
    # The cache is sorted by library: its folders do not come in the order they are searched in.
    tree.library("/usr/local/lib", "libown.so.1", "1.0.0")
    tree.library(f"{libs}/libfakeroot", "libfakeroot-0.so")
    names = ("x86_64-linux-gnu/libc.so.6", "x86_64-linux-gnu/libfakeroot/libfakeroot-0.so")
    tree.file("/etc/ld.so.cache", loader_cache([*(f"/lib/{n}" for n in names), "/usr/local/lib/libown.so.1"]))
    python(tree, "3.12", GLIBC, needed=["libc.so.6"])
    tree.folder("/usr/lib/python3/dist-packages/evdev")
    desktop(tree, libs, f"{libs}/qt6/qml", kf="6.33.0")
    module(tree, f"{libs}/qt6/qml", "org.kde.kdeconnect", "26.12.0", qt_note())
    tree.folder(f"{libs}/cmake/Qt6", f"{libs}/cmake/LayerShellQt", "/usr/share/ECM")
    qtpaths(tree, "/usr/bin/qtpaths6", f"{libs}/qt6/qml", libs)
    bigscreen(tree)
    tools(tree, flatpak="1.14.6")
    tree.tools("/usr/bin", "crontab")
    tree.tools("/usr/lib/qt6/bin", "qsb")
    devices(tree)
    portals(tree)
    for name in ("gnome-keyring", "gtk", "kwallet", "plasmanotify"):
        tree.file(f"/usr/share/xdg-desktop-portal/portals/{name}.portal", "[portal]\nInterfaces=\n")
    systemd(tree, running(tree))
    tree.process(800, "wireplumber")
    tree.file("/var/lib/systemd/linger/tv")
    tree.file("/usr/sbin/usermod", "", 0o755)
    tree.file(
        "/usr/lib/udev/rules.d/40-kdeconnect-uinput.rules", '# uinput\nKERNEL=="uinput", TAG+="uaccess"\n'
    )
    tree.file("/sys/module/apparmor/parameters/enabled", "Y\n")
    tree.file("/proc/self/attr/current", "unconfined\n")
    flags = "fpu cx16 lahf_lm popcnt sse4_1 sse4_2 ssse3 avx avx2 bmi1 bmi2 f16c fma abm movbe xsave"
    tree.file("/proc/cpuinfo", f"processor\t: 0\nflags\t\t: {flags}\n")
    session = "/usr/share/wayland-sessions/plasma-bigscreen-wayland.desktop"
    tree.tools("/usr/bin", "apt", "apt-get")
    tree.tool("/usr/bin/dpkg", {f"-S {session}": f"plasma-bigscreen: {session}"})
    tree.file("/var/lib/dpkg/status", "Package: kf6-kcoreaddons\nStatus: install ok installed\n")
    os_release(
        tree, ID="neon", ID_LIKE="ubuntu debian", VERSION_ID="24.04", PRETTY_NAME="KDE neon User Edition"
    )
    return environment(tree, DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/1000/bus")


def fedora(root: Path) -> dict[str, str]:
    """Fedora KDE: lib64, Qt's tools under other names, SELinux; Bigscreen installed, not running."""
    tree = Tree(root)
    tree.folder("/usr/lib64", "/usr/lib")
    tree.link("/lib", "usr/lib")
    tree.link("/lib64", "usr/lib64")
    tree.library("/usr/lib64", "libc.so.6", defines=["GLIBC_2.2.5", "GLIBC_2.42"])
    tree.file("/usr/lib64/ld-linux-x86-64.so.2", elf(), 0o755)
    # A 32-bit copy in the other half of the multilib pair.
    tree.file("/usr/lib/libQt6Core.so.6", elf(machine=3, bits=32), 0o755)
    python(tree, "3.15", GLIBC, stdlib="/usr/lib64/python3.15", needed=["libc.so.6"])
    desktop(tree, "/usr/lib64", "/usr/lib64/qt6/qml", tag="Qt_6.12_PRIVATE_API")
    qtpaths(tree, "/usr/bin/qtpaths-qt6", "/usr/lib64/qt6/qml", "/usr/lib64")
    bigscreen(tree)
    tools(tree, "qml6", "qdbus6", "cec-client")
    tree.tools("/usr/bin", "qml-qt6", "qdbus-qt6", "dnf", "dnf5")
    devices(tree)
    portals(tree)
    systemd(tree)
    session = "/usr/share/wayland-sessions/plasma-bigscreen-wayland.desktop"
    tree.tool("/usr/bin/rpm", {f"-qf {session}": "plasma-bigscreen-6.8.4-1.fc45.x86_64"})
    tree.file("/usr/sbin/usermod", "", 0o755)
    tree.file("/sys/fs/selinux/enforce", "1")
    tree.file("/proc/self/attr/current", "unconfined_u:unconfined_r:unconfined_t:s0\0")
    os_release(tree, ID="fedora", VERSION_ID="45", VARIANT_ID="kde", PRETTY_NAME="Fedora Linux 45")
    return environment(tree)


def fedora_arm(root: Path) -> dict[str, str]:
    """Fedora 45 on aarch64 with Plasma Bigscreen running, as it is after its packages and before
    the suite's printed root steps: no qml program, compiler, Python headers or PipeWire tools, and no
    KDE Bigscreen UI. Agrees with a probe report made on such a system (1 January 2027)."""
    tree = Tree(root)
    libs, qml, loader = "/usr/lib64", "/usr/lib64/qt6/qml", "/lib/ld-linux-aarch64.so.1"
    tree.folder(libs, "/usr/lib")
    tree.link("/lib", "usr/lib")
    tree.link("/lib64", "usr/lib64")
    tree.library(libs, "libc.so.6", machine=ARM, defines=["GLIBC_2.17", "GLIBC_2.44"])
    tree.file("/usr/lib/ld-linux-aarch64.so.1", elf(machine=ARM), 0o755)
    python(tree, "3.15", loader, stdlib="/usr/lib64/python3.15", machine=ARM, needed=["libc.so.6"])
    for path in ("/usr/include/python3.15/Python.h", "/usr/include/stdio.h", "/usr/include/linux/input.h"):
        tree.remove(path)
    desktop(tree, libs, qml, qt="6.12.1", kf="6.33.0", tag="Qt_6.12_PRIVATE_API", loader=loader, machine=ARM)
    tree.remove(f"{qml}/org/kde/bigscreen/ui/qmldir")
    qtpaths(tree, "/usr/bin/qtpaths6", qml, libs, qt="6.12.1")
    bigscreen(tree)
    absent = ("qml6", "qdbus6", "pw-dump", "pw-record", "pw-play", "mpv", "ffmpeg", "cmake", "cc", "c++")
    tools(tree, *absent, pipewire="1.6.12", flatpak="1.18.6", arch="aarch64")
    tree.tools("/usr/bin", "qdbus-qt6", "dnf", "dnf5")
    devices(tree)
    portals(tree)
    systemd(tree, running(tree))
    session = "/usr/share/wayland-sessions/plasma-bigscreen-wayland.desktop"
    tree.tool("/usr/bin/rpm", {f"-qf {session}": "plasma-bigscreen-6.8.4-2.fc45.aarch64"})
    tree.file("/usr/sbin/usermod", "", 0o755)
    tree.file("/sys/fs/selinux/enforce", "1")
    tree.file("/proc/self/attr/current", "unconfined_u:unconfined_r:unconfined_t:s0-s0:c0.c1023\0")
    os_release(
        tree, ID="fedora", VERSION_ID="45", VARIANT_ID="cloud", PRETTY_NAME="Fedora Linux 45 (Cloud Edition)"
    )
    return environment(tree)


def musl_base(tree: Tree, version: str = "3.14") -> None:
    tree.folder("/usr/lib")
    tree.link("/lib", "usr/lib")
    tree.link("/bin", "usr/bin")
    tree.file("/usr/lib/ld-musl-x86_64.so.1", elf(soname="libc.musl-x86_64.so.1", tail=b"\x001.2.6\0"), 0o755)
    python(tree, version, MUSL, needed=["libc.musl-x86_64.so.1"])
    desktop(tree, "/usr/lib", "/usr/lib/qt6/qml", loader=MUSL)
    qtpaths(tree, "/usr/lib/qt6/bin/qtpaths6", "/usr/lib/qt6/qml", "/usr/lib")
    bigscreen(tree)
    devices(tree)
    portals(tree)


def alpine(root: Path) -> dict[str, str]:
    """A phone or television system made of Alpine packages with systemd (musl, doas, apk)."""
    tree = Tree(root)
    musl_base(tree)
    tools(tree, "sudo")
    systemd(tree, running(tree))
    session = "/usr/share/wayland-sessions/plasma-bigscreen-wayland.desktop"
    tree.tool(
        "/usr/bin/apk", {f"info --who-owns {session}": f"{session} is owned by plasma-bigscreen-6.8.4-r0"}
    )
    tree.tools("/usr/bin", "doas")
    tree.file("/usr/sbin/adduser", "", 0o755)
    os_release(tree, ID="alpine", VERSION_ID="3.25.0", PRETTY_NAME="Alpine Linux v3.25")
    return environment(tree)


def void(root: Path) -> dict[str, str]:
    """musl and runit with a per-user runsvdir: no systemd anywhere."""
    tree = Tree(root)
    musl_base(tree)
    tools(tree, "busctl", "cc", "c++", "cmake")
    running(tree)
    tree.folder("/run/runit")
    tree.process(700, "runsvdir")
    session = "/usr/share/wayland-sessions/plasma-bigscreen-wayland.desktop"
    tree.tool("/usr/bin/xbps-query", {f"-o {session}": f"plasma-bigscreen-6.8.4_1: {session} (regular file)"})
    tree.tools("/usr/bin", "xbps-install")
    tree.file("/usr/sbin/usermod", "", 0o755)
    os_release(tree, ID="void", PRETTY_NAME="Void Linux")
    return environment(tree)


def nixos(root: Path) -> dict[str, str]:
    """Everything in /nix/store, reached through the system profile."""
    tree = Tree(root)
    store = "/nix/store/00000000000000000000000000000000-"
    glibc, qt, kde = store + "glibc-2.42", store + "qtbase-6.12.0", store + "plasma-6.8.4"
    loader = glibc + "/lib/ld-linux-x86-64.so.2"
    tree.file(loader, elf(), 0o755)
    tree.library(glibc + "/lib", "libc.so.6", defines=["GLIBC_2.42"])
    real = store + "python3-3.14.0/bin/python3.14"
    python(tree, "3.14", loader, real, store + "python3-3.14.0/lib/python3.14", needed=["libc.so.6"])
    desktop(tree, qt + "/lib", qt + "/lib/qt-6/qml", kde + "/bin", loader=loader)
    # The shell is a wrapper; the program behind it names every library folder it uses.
    tree.remove(kde + "/bin/plasmashell")
    tree.tool(kde + "/bin/plasmashell")
    tree.file(
        kde + "/bin/.plasmashell-wrapped", elf(interpreter=loader, runpath=f"{qt}/lib:$ORIGIN/../lib"), 0o755
    )
    tree.folder(kde + "/lib")
    bigscreen(tree, kde)
    qtpaths(tree, qt + "/bin/qtpaths", qt + "/lib/qt-6/qml", qt + "/lib", qt)
    profile = "/run/current-system/sw"
    for name in ("plasmashell", ".plasmashell-wrapped", "kwin_wayland", "plasma-bigscreen-wayland"):
        tree.link(f"{profile}/bin/{name}", f"{kde}/bin/{name}")
    tree.link(f"{profile}/bin/python3", real)
    tree.link(f"{profile}/bin/qtpaths", qt + "/bin/qtpaths")
    tree.link(f"{profile}/lib/qt-6/qml", qt + "/lib/qt-6/qml")
    tree.link(f"{profile}/share", kde + "/share")
    tools(tree)
    for tool in list(tree.at("/usr/bin").iterdir()):
        tool.rename(tree.at(f"{profile}/bin/{tool.name}"))
    tree.tools(f"{profile}/bin", "nix", "nix-env")
    devices(tree)
    session = running(tree)
    systemd(tree, session)
    tree.at("/usr/bin/systemctl").rename(tree.at(f"{profile}/bin/systemctl"))
    tree.file("/etc/NIXOS")
    os_release(tree, ID="nixos", VERSION_ID="26.11", PRETTY_NAME="NixOS 26.11")
    return environment(tree, f"{profile}/bin", XDG_DATA_DIRS=f"{profile}/share", NIX_PROFILES=profile)


def custom_prefix(root: Path) -> dict[str, str]:
    """Plasma built from source into /opt/kde (kde-builder) over a distribution's glibc and Qt."""
    tree = Tree(root)
    libs, kde = "/usr/lib", "/opt/kde"
    tree.link("/lib64", "usr/lib")
    tree.link("/usr/lib64", "lib")
    tree.library(libs, "libc.so.6", defines=["GLIBC_2.42"])
    tree.file(f"{libs}/ld-linux-x86-64.so.2", elf(), 0o755)
    python(tree, "3.14", GLIBC, needed=["libc.so.6"])
    desktop(tree, f"{kde}/lib64", f"{kde}/lib64/qml", f"{kde}/bin", plasma="6.8.80")
    qtpaths(tree, "/usr/bin/qtpaths6", f"{libs}/qt6/qml", libs)
    module(tree, f"{libs}/qt6/qml", "QtQuick")
    bigscreen(tree, kde, "6.8.80git")
    tools(tree)
    devices(tree)
    portals(tree)
    session = {
        **running(tree),
        "XDG_DATA_DIRS": f"{kde}/share:/usr/share",
        "QML2_IMPORT_PATH": f"{kde}/lib64/qml",
        "LD_LIBRARY_PATH": f"{kde}/lib64",
        "PATH": f"{kde}/bin:/usr/bin",
    }
    tree.process(900, "plasmashell", session)
    systemd(tree, session)
    tree.tool("/usr/bin/pacman")
    os_release(tree, ID="arch", PRETTY_NAME="Arch Linux")
    return environment(tree, f"{kde}/bin:/usr/bin")


def unknown(root: Path) -> dict[str, str]:
    """A distribution nobody has heard of: no os-release and no package manager this suite knows,
    but everything the components need."""
    tree = Tree(root)
    libs = "/usr/lib64"
    tree.link("/lib64", "usr/lib64")
    tree.library(libs, "libc.so.6", defines=["GLIBC_2.41"])
    tree.file(f"{libs}/ld-linux-x86-64.so.2", elf(), 0o755)
    python(tree, "3.13", GLIBC, needed=["libc.so.6"])
    desktop(tree, libs, f"{libs}/qt6/qml")
    qtpaths(tree, "/usr/bin/qtpaths6", f"{libs}/qt6/qml", libs)
    bigscreen(tree)
    tools(tree)
    devices(tree)
    portals(tree)
    systemd(tree, running(tree))
    return environment(tree)


ALL = {f.__name__: f for f in (neon, fedora, alpine, void, nixos, custom_prefix, unknown)}
# Of another processor than the others.
EVERY = {**ALL, fedora_arm.__name__: fedora_arm}


def look(name: str) -> dict:
    """The probe's report on one of the systems, with a session bus that answers."""
    # A socket's path may have 108 bytes, so not pytest's long folder.
    with tempfile.TemporaryDirectory(prefix="probe-", dir="/tmp") as folder:
        root = Path(folder).resolve()
        environ = EVERY[name](root)
        with session_bus(Tree(root)):
            return report(environ)
