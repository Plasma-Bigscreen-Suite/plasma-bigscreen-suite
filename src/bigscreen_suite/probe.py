#!/usr/bin/env python3
"""What this computer has, as facts: the capability probe (docs/contracts.md, section 15).

    bigscreen-suite probe [--json] [--only SECTION,...] [--cache [FILE]]
    python3 bigscreen_probe.py [--json] [--only SECTION,...] [--cache [FILE]]

One file, the standard library only, and Python 3.9 syntax, so it runs under whatever `python3` a
system has, before anything else is decided. It only reads: files, and the system's own tools with
a five second limit each. It needs no privileges and no network, writes nothing but the file of
`--cache`, and never runs anything that was downloaded. Nothing in it knows a distribution by name;
`/etc/os-release` is reported for the wording of package instructions and decides nothing.

Every fact says where it came from and how sure it is:

    {"value": "6.12.0", "source": "...", "confidence": "exact", "alternatives": [], "note": ""}

    exact      the authoritative source answered
    derived    inferred from a file name or a second-hand source
    ambiguous  sources disagree; `value` is the most trusted one, `alternatives` the others
    unknown    no source answered; `value` is null

Stand-ins, for tests and for looking at another system's files:

    BIGSCREEN_PROBE_ROOT=/path     every absolute path is read under this folder. It is data: none
                                   of its programs is ever run
    BIGSCREEN_PROBE_FACTS=file     this report instead of looking
    BIGSCREEN_SUITE_LIBDIRS=a:b    these library folders instead of the system's
    BIGSCREEN_REMOTE_GROUPS, BIGSCREEN_REMOTE_UINPUT   the user's groups, and /dev/uinput
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import hashlib
import importlib.util
import json
import mmap
import os
import platform
import re
import socket
import struct
import subprocess
import sys
import sysconfig
import typing

SCHEMA = 1
PROBE_VERSION = "1.2.0"
TIMEOUT = 5
EXACT, DERIVED, AMBIGUOUS, UNKNOWN = "exact", "derived", "ambiguous", "unknown"

SESSION_FILE = "wayland-sessions/plasma-bigscreen-wayland.desktop"
SHELL = "org.kde.plasma.bigscreen"
SHELL_PACKAGE = "plasma/shells/" + SHELL + "/metadata.json"
# Exported by the session's own start script (plasma-bigscreen-common-env); XDG_CURRENT_DESKTOP and
# XDG_SESSION_DESKTOP are plain "KDE" in a Bigscreen session and tell nothing.
MARKERS = {"PLASMA_PLATFORM": "mediacenter", "PLASMA_DEFAULT_SHELL": SHELL}
# What KDE Bigscreen UI needs from KDE Frameworks at run time.
FRAMEWORKS = ("libKF6ColorScheme.so.6", "libKF6ConfigCore.so.6", "libKF6CoreAddons.so.6", "libKF6I18n.so.6")
# Fact names use "_" for the dots of the module's name: qt.modules.org_kde_bigscreen_ui.present.
MODULES = (
    "org.kde.bigscreen",
    "org.kde.bigscreen.ui",
    "org.kde.kdeconnect",
    "org.kde.kirigami",
    "org.kde.layershell",
    "QtMultimedia",
    "QtQuick",
)
PRIVATE_PREFIX = "bigscreen-suite/bigscreen-ui"


class ProbeError(ValueError):
    """The probe was asked for something it cannot do; exit status 2."""


# Facts ---------------------------------------------------------------------------------------


def fact(value, source="", confidence=EXACT, alternatives=(), note=""):
    """One fact. A value of None is always `unknown`."""
    return {
        "value": value,
        "source": source,
        "confidence": UNKNOWN if value is None else confidence,
        "alternatives": list(alternatives),
        "note": note,
    }


def leading_version(text):
    """The dotted number `text` starts with, after a package epoch ("4:6.8.4-0zneon" is 6.8.4)."""
    found = re.match(r"\s*(?:\d+:)?[vV]?(\d+(?:\.\d+)*)", text or "")
    return found[1] if found else None


def version_fact(text, source, confidence=EXACT):
    """A version as a fact: text with more than a dotted number in it is only `derived`."""
    text = (text or "").strip()
    number = leading_version(text)
    if number is None or number == text:
        return fact(number, source, confidence, note="" if number or not text else "not a version: " + text)
    return fact(number, source, DERIVED, note="from " + text)


def _agree(one, other):
    """Whether two values say the same; "6.12" and "6.12.0" do."""
    if isinstance(one, str) and isinstance(other, str):
        return one == other or one.startswith(other + ".") or other.startswith(one + ".")
    return one == other


def settle(candidates, note=""):
    """One fact from several, the most trusted first; those that disagree are its alternatives."""
    known = [c for c in candidates if c["confidence"] != UNKNOWN]
    if not known:
        notes = [c["note"] for c in candidates if c["note"]]
        return fact(None, note="; ".join([note] if note else notes))
    best = known[0]
    others = [c for c in known[1:] if not _agree(best["value"], c["value"])]
    if not others:
        return dict(best, note=note or best["note"])
    said = ["{}: {}".format(c["value"], c["source"]) for c in others]
    return fact(best["value"], best["source"], AMBIGUOUS, said, note or best["note"])


def lookup(facts, path):
    """The fact at a dotted path; an `unknown` one when this report has none there."""
    here = facts
    for part in path.split("."):
        here = here.get(part) if isinstance(here, dict) else None
    if isinstance(here, dict) and "confidence" in here and "value" in here:
        return here
    return fact(None, note="this probe reports no " + path)


def value(facts, path):
    return lookup(facts, path)["value"]


def unique(items):
    return list(dict.fromkeys(items))


# ELF files -----------------------------------------------------------------------------------

MACHINES = {
    3: "i386",
    21: "ppc64le",
    22: "s390x",
    40: "arm",
    62: "x86_64",
    183: "aarch64",
    243: "riscv64",
    258: "loongarch64",
}
ALIASES = {"amd64": "x86_64", "arm64": "aarch64", "i486": "i386", "i586": "i386", "i686": "i386"}
QT_NOTE = b"qt-project!\x00"  # owner of the note .note.qt.metadata: metadata version, major, minor
QT_NOTE_WITHIN = 1 << 16
MOST = 4096  # no list read from a file is longer than this


def machine_name(name):
    """One name per architecture ("arm64" is aarch64, "armv7l" is arm)."""
    name = name.lower()
    return "arm" if re.match(r"armv\d", name) else ALIASES.get(name, name)


class Elf:
    """What the header, the dynamic section and the version tables of an ELF file say, read
    without running it. ValueError or struct.error for anything else (read_elf turns both into
    None)."""

    def __init__(self, data):
        if data[:4] != b"\x7fELF" or data[4] not in (1, 2) or data[5] not in (1, 2):
            raise ValueError("not an ELF file")
        self.data = data
        self.bits = 32 * data[4]
        self.endianness = "little" if data[5] == 1 else "big"
        self.order = "<" if data[5] == 1 else ">"
        wide = self.bits == 64
        head = self._unpack("HHIQQQIHHHHHH" if wide else "HHIIIIIHHHHHH", 16)
        self.machine = MACHINES.get(head[1], f"elf-{head[1]}")
        self.interpreter = ""
        self.needed = []
        self.soname = ""
        self.search = []  # DT_RUNPATH, else DT_RPATH, entry by entry, $ORIGIN not replaced
        self.defines = set()  # the version names this library defines
        self.requires = {}  # {library: [version names]} this file needs
        self._load = []
        dynamic = None
        for index in range(min(head[9], MOST)):
            at = head[4] + index * head[8]
            if wide:
                kind, _, offset, address, _, size = self._unpack("IIQQQQ", at)
            else:
                kind, offset, address, _, size = self._unpack("IIIII", at)
            if kind == 1:
                self._load.append((address, offset, size))
            elif kind == 2:
                dynamic = (offset, size)
            elif kind == 3:
                self.interpreter = self._text(offset)
        if dynamic:
            self._dynamic(*dynamic)

    def _unpack(self, form, at):
        return struct.unpack_from(self.order + form, self.data, at)

    def _text(self, at):
        end = self.data.find(b"\0", at, at + MOST)
        if at < 0 or end < 0:
            raise ValueError("text without an end")
        return bytes(self.data[at:end]).decode("utf-8", "replace")

    def _offset(self, address):
        for start, offset, size in self._load:
            if start <= address < start + size:
                return address - start + offset
        raise ValueError("address outside the file")

    def _dynamic(self, offset, size):
        form = "qQ" if self.bits == 64 else "iI"
        step = struct.calcsize("<" + form)
        entries = []
        for at in range(offset, offset + min(size, MOST * step), step):
            tag, number = self._unpack(form, at)
            if tag == 0:
                break
            entries.append((tag, number))
        tags = dict(entries)
        if 5 not in tags:  # DT_STRTAB
            return
        names = self._offset(tags[5])
        self.needed = [self._text(names + number) for tag, number in entries if tag == 1]
        if 14 in tags:
            self.soname = self._text(names + tags[14])
        found = tags.get(29, tags.get(15))  # DT_RUNPATH, DT_RPATH
        if found is not None:
            self.search = [part for part in self._text(names + found).split(":") if part]
        if 0x6FFFFFFC in tags:  # DT_VERDEF
            at = self._offset(tags[0x6FFFFFFC])
            for _ in range(min(tags.get(0x6FFFFFFD, 0), MOST)):
                _, flags, _, _, _, auxiliary, following = self._unpack("HHHHIII", at)
                if not flags & 1:  # 1: the library's own name, not a version
                    self.defines.add(self._text(names + self._unpack("I", at + auxiliary)[0]))
                if not following:
                    break
                at += following
        if 0x6FFFFFFE in tags:  # DT_VERNEED
            at = self._offset(tags[0x6FFFFFFE])
            for _ in range(min(tags.get(0x6FFFFFFF, 0), MOST)):
                _, count, library, auxiliary, following = self._unpack("HHIII", at)
                versions = self.requires.setdefault(self._text(names + library), [])
                here = at + auxiliary
                for _ in range(min(count, MOST)):
                    _, flags, _, name, after = self._unpack("IHHII", here)
                    if not flags & 2:  # 2: weak, which the loader does not insist on
                        versions.append(self._text(names + name))
                    if not after:
                        break
                    here += after
                if not following:
                    break
                at += following


def read_elf(data):
    """The Elf of a file's bytes; None when it is not one, or is cut off or garbled."""
    try:
        return Elf(data)
    except (struct.error, ValueError, IndexError, OverflowError):
        return None


def qt_built_for(data):
    """The Qt "major.minor" a Qt or QML plugin was built for, from its metadata note; "" unknown."""
    at = data.find(QT_NOTE, 0, QT_NOTE_WITHIN)
    header = data[at + len(QT_NOTE) : at + len(QT_NOTE) + 3] if at >= 0 else b""
    return f"{header[1]}.{header[2]}" if len(header) == 3 and header[1] == 6 else ""


def libc_kind(loader):
    """The C library a loader belongs to, from the loader's file name."""
    name = loader.rsplit("/", 1)[-1]
    if name.startswith("ld-musl"):
        return "musl"
    return "glibc" if re.match(r"ld-linux|ld64?\.so|ld-\d", name) else "other"


def highest(names, prefix):
    """The highest N.N of the version names that are `prefix` and a dotted number; None: none."""
    found = [n[len(prefix) :] for n in names if re.fullmatch(re.escape(prefix) + r"\d+(\.\d+)*", n)]
    return max(found, key=lambda n: [int(part) for part in n.split(".")], default=None)


def from_origin(folders, origin):
    """A program's own library folders, `$ORIGIN` being the folder the program is in."""
    return [re.sub(r"\$\{?ORIGIN\}?", lambda _: origin, folder) for folder in folders]


# The system being looked at ------------------------------------------------------------------


class Host:
    """The files, environment and tools the facts are read from. Paths are those of the probed
    system; every method takes a missing or unreadable file as an answer, not as an error."""

    def __init__(self, environ, libdirs=None):
        self.environ = dict(environ)
        self.root = self.environ.get("BIGSCREEN_PROBE_ROOT", "").rstrip("/")
        if self.root and not os.path.isdir(self.root):
            raise ProbeError("BIGSCREEN_PROBE_ROOT is not a folder: " + self.root)
        named = [f for f in self.environ.get("BIGSCREEN_SUITE_LIBDIRS", "").split(":") if f]
        self.libdirs = list(libdirs) if libdirs is not None else (named or None)
        self.uid = os.getuid()
        self.errors = []
        self._known = {}

    def once(self, name, find):
        """`find()`, asked once per probe."""
        if name not in self._known:
            self._known[name] = find()
        return self._known[name]

    # Files.

    def shown(self, path):
        """`path` as the probed system names it."""
        if self.root and (path == self.root or path.startswith(self.root + "/")):
            return path[len(self.root) :] or "/"
        return path

    def resolve(self, path):
        """The file behind `path`, every link followed inside the probed system."""
        if not self.root:
            return os.path.realpath(path)
        left = self.shown(path).split("/")[::-1]
        done, links = "", 0
        while left:
            part = left.pop()
            if part in ("", "."):
                continue
            if part == "..":
                done = done.rpartition("/")[0]
                continue
            try:
                target = os.readlink(self.root + done + "/" + part)
            except OSError:
                done += "/" + part
                continue
            links += 1
            if links > 40:
                return self.shown(path)
            if target.startswith("/"):
                target, done = self.shown(target), ""
            left += target.split("/")[::-1]
        return done or "/"

    def at(self, path):
        """Where this computer has the probed system's `path`."""
        return self.root + self.resolve(path) if self.root else path

    def exists(self, path):
        return os.path.exists(self.at(path))

    def is_dir(self, path):
        return os.path.isdir(self.at(path))

    def allowed(self, path, mode=os.R_OK):
        return os.access(self.at(path), mode)

    def list(self, path):
        try:
            return sorted(os.listdir(self.at(path)))
        except OSError:
            return []

    def text(self, path, limit=1 << 20):
        """The file's text (at most `limit` bytes of it), None when it cannot be read."""
        try:
            with open(self.at(path), "rb") as file:
                return file.read(limit).decode("utf-8", "replace")
        except OSError:
            return None

    def line(self, path):
        return (self.text(path) or "").strip()

    def data(self, path):
        """The file's bytes (mapped, not read); b"" when it cannot be read or is empty."""
        try:
            with open(self.at(path), "rb") as file:
                return mmap.mmap(file.fileno(), 0, access=mmap.ACCESS_READ)
        except (OSError, ValueError):
            return b""

    def elf(self, path):
        return self.once(("elf", path), lambda: read_elf(self.data(path)))

    # The environment and programs.

    def folders_in(self, name, separator=":"):
        """The absolute folders of a search variable: this environment's, then the session's."""
        values = [self.environ.get(name, ""), self.session_environment().get(name, "")]
        return unique(f for v in values for f in v.split(separator) if f.startswith("/"))

    def which(self, name):
        """The program `name` on PATH, None when there is none."""
        for folder in unique(f for f in self.environ.get("PATH", "").split(":") if f):
            path = folder + "/" + name
            if os.path.isfile(self.at(path)) and self.allowed(path, os.X_OK):
                return path
        return None

    def command(self, program):
        """What starts `program` here; None under BIGSCREEN_PROBE_ROOT, whose files are another
        system's: they are read, and never run."""
        return None if self.root else program

    def run(self, argv, **extra):
        """(exit status, output, error output) of one of the system's own tools; None when it is
        not there, cannot run or takes too long."""
        program = argv[0] if argv[0].startswith("/") else self.which(argv[0])
        command = self.command(program) if program else None
        if command is None:
            return None
        env = {k: v for k, v in self.environ.items() if k not in ("LANGUAGE", "LD_PRELOAD")}
        # No tool may open a window or talk to the television's display.
        env.update({k: v for k, v in extra.items() if v}, LC_ALL="C", QT_QPA_PLATFORM="offscreen")
        try:
            done = subprocess.run(
                [command, *argv[1:]],
                env=env,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=TIMEOUT,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as error:
            self.errors.append(f"{argv[0]}: {type(error).__name__}")
            return None
        return done.returncode, done.stdout.decode("utf-8", "replace"), done.stderr.decode("utf-8", "replace")

    def said(self, *argv):
        """A tool's output when it succeeds, else None."""
        done = self.run(argv)
        return done[1].strip() if done and done[0] == 0 else None

    def processes(self):
        """{process id: name} of this user's own processes."""

        def find():
            found = {}
            for pid in self.list("/proc"):
                try:
                    if pid.isdigit() and os.stat(self.at("/proc/" + pid)).st_uid == self.uid:
                        found[pid] = self.line("/proc/" + pid + "/comm")
                except OSError:  # it ended meanwhile
                    continue
            return found

        return self.once("processes", find)

    def runtime_dir(self):
        named = self.environ.get("XDG_RUNTIME_DIR", "")
        default = f"/run/user/{self.uid}"
        return named or (default if self.is_dir(default) else "")

    def manager_environment(self):
        """The user manager's environment; None when no `systemctl --user` answers from here (over
        ssh without XDG_RUNTIME_DIR it is asked through the folder every login has)."""

        def find():
            done = self.run(["systemctl", "--user", "show-environment"], XDG_RUNTIME_DIR=self.runtime_dir())
            if done is None or done[0] != 0:
                return None
            return dict(line.split("=", 1) for line in done[1].splitlines() if "=" in line)

        return self.once("manager", find)

    def shell_environments(self):
        """[(environment, source)] of this user's plasmashell processes (a wrapper's name starts
        with a dot, and the kernel keeps 15 characters)."""

        def find():
            found = []
            for pid, name in self.processes().items():
                if name.lstrip(".").startswith("plasmashell"):
                    path = "/proc/" + pid + "/environ"
                    text = self.text(path) or ""
                    found.append((dict(v.split("=", 1) for v in text.split("\0") if "=" in v), path))
            return found

        return self.once("shells", find)

    def session_environment(self):
        """The search paths of the graphical session, for a probe started over ssh."""
        shells = self.shell_environments()
        return shells[0][0] if shells else (self.manager_environment() or {})

    # Where things are installed.

    def profiles(self):
        """Nix profiles: NIX_PROFILES, and the system's own."""
        named = self.folders_in("NIX_PROFILES", " ")
        return unique(p for p in [*named, "/run/current-system/sw"] if self.is_dir(p))

    def data_dirs(self):
        found = [*self.folders_in("XDG_DATA_DIRS"), "/usr/local/share", "/usr/share"]
        found += [profile + "/share" for profile in self.profiles()]
        return unique(f.rstrip("/") for f in found if self.is_dir(f))

    def prefixes(self):
        """Installation prefixes: the parents of the data folders and of the folders on PATH (what
        a custom prefix, such as kde-builder's, puts in the environment), then /usr."""
        found = [f[: -len("/share")] for f in self.data_dirs() if f.endswith("/share")]
        found += [
            f.rstrip("/")[: -len("/bin")] for f in self.folders_in("PATH") if f.rstrip("/").endswith("/bin")
        ]
        found += self.folders_in("QT_ROOT_DIR") + self.folders_in("CMAKE_PREFIX_PATH")
        return unique([p for p in found if p and "flatpak" not in p] + ["/usr"])

    def data_home(self):
        named = self.environ.get("XDG_DATA_HOME", "")
        return named if named.startswith("/") else self.environ.get("HOME", "") + "/.local/share"

    # The C library, and the libraries programs load.

    def python(self):
        """The program whose header stands for this system's own programs: this Python, or under
        BIGSCREEN_PROBE_ROOT that system's."""
        if not self.root:
            return sys.executable
        return self.which("python3") or self.which("sh") or "/bin/sh"

    def own_elf(self):
        return self.elf(self.python())

    def machine(self):
        """This userland's architecture: a 32-bit one on a 64-bit kernel is not the kernel's."""
        elf = self.own_elf()
        return elf.machine if elf else machine_name(platform.machine())

    def triplets(self, prefix):
        """The Debian-style architecture folders in <prefix>/lib that are this machine's."""
        ours = self.machine().split("64le")[0]
        names = self.list(prefix + "/lib")
        return [n for n in names if re.fullmatch(re.escape(ours) + r"\w*-linux-(gnu|musl)\w*", n)]

    def library_folders(self):
        """Every folder shared libraries are looked for in, each once. Which copy of one library
        is loaded is for `library`: the loader's cache decides that library by library."""

        def find():
            found = list(self.first_folders())
            found += [path.rpartition("/")[0] for paths in self.cached().values() for path in paths]
            loader = self.loader()
            if libc_kind(loader) == "musl":
                named = self.text(f"/etc/ld-musl-{self.machine()}.path")
                found += re.split(r"[:\n]", named or "/lib:/usr/local/lib:/usr/lib")
            for prefix in [*self.prefixes(), ""]:
                found += [prefix + "/lib/" + triplet for triplet in self.triplets(prefix)]
                found += [prefix + "/lib64", prefix + "/lib"]
            return unique(self.resolve(f) for f in found if f.startswith("/") and self.is_dir(f))

        return self.libdirs if self.libdirs is not None else self.once("folders", find)

    def first_folders(self):
        """The folders the loader looks in before its cache: the environment's, then the ones the
        session's own programs name."""

        def find():
            found = self.folders_in("LD_LIBRARY_PATH")
            for name in ("plasmashell", ".plasmashell-wrapped", "kwin_wayland", ".kwin_wayland-wrapped"):
                program = self.which(name)
                elf = self.elf(self.resolve(program)) if program else None
                if elf:
                    origin = self.resolve(program).rpartition("/")[0]
                    found += from_origin(elf.search, origin)
            return unique(self.resolve(f) for f in found if f.startswith("/") and self.is_dir(f))

        return [] if self.libdirs is not None else self.once("first folders", find)

    def cached(self):
        """{library: [path]} of glibc's /etc/ld.so.cache, the copy the loader takes first."""
        return self.once("cache", self._cache)

    def _cache(self):
        """Read directly: `ldconfig` may be missing or need a path only root has."""
        data = self.data("/etc/ld.so.cache")
        start = data.find(b"glibc-ld.so.cache1.1")
        if start < 0:
            return {}
        try:
            order = ">" if data[start + 28] & 3 == 3 else "<"
            count = struct.unpack_from(order + "I", data, start + 20)[0]
            found = {}
            for index in range(min(count, 1 << 16)):
                at = start + struct.unpack_from(order + "I", data, start + 48 + index * 24 + 8)[0]
                path = bytes(data[at : data.find(b"\0", at, at + MOST)]).decode("utf-8", "replace")
                found.setdefault(path.rpartition("/")[2], []).append(path)
            return found
        except (struct.error, IndexError):
            self.errors.append("/etc/ld.so.cache: garbled")
            return {}

    def loader(self):
        """The dynamic loader this system's own programs ask for; "" when that cannot be read."""
        elf = self.own_elf()
        return elf.interpreter if elf else ""

    def library(self, name, search=()):
        """The shared library `name` as programs here find it (`search` first), None when absent.
        A copy for another architecture (a multilib folder) is passed over, as the loader does."""
        own = self.own_elf()
        places = [folder + "/" + name for folder in [*search, *self.first_folders()]]
        if self.libdirs is None:
            # Builds for a newer processor are the same version, and only some computers use them.
            cached = [p for p in self.cached().get(name, []) if "/glibc-hwcaps/" not in p]
            places += [self.resolve(p.rpartition("/")[0]) + "/" + name for p in cached]
        for path in unique(places + [folder + "/" + name for folder in self.library_folders()]):
            if self.exists(path):
                elf = self.elf(path) if own else None
                if elf is None or (elf.machine, elf.bits) == (own.machine, own.bits):
                    return path
        return None

    def library_version(self, name):
        """The version of `name` (libX.so.6), from the name of the file it leads to and, for Qt,
        from the versions it defines."""
        path = self.library(name)
        if path is None:
            return fact(None, note=name + " was not found")
        real = self.resolve(path)
        number = real.rsplit("/", 1)[-1][len(name.rsplit(".", 1)[0]) + 1 :]
        found = [fact(number, real)] if re.fullmatch(r"\d+(\.\d+)+", number) else []
        if name.startswith("libQt6"):
            elf = self.elf(path)
            minor = highest(elf.defines, "Qt_6.") if elf else None
            if minor:
                found.append(fact("6." + minor, "the versions " + real + " defines", DERIVED))
        return settle(found or [fact(None, note=real + " carries no version")])

    # Qt.

    def qtpaths(self):
        """[program] that may answer for Qt 6, under the names and in the folders in use."""
        found = [self.environ.get("QTPATHS", "")]
        found += [self.which(n) for n in ("qtpaths6", "qtpaths-qt6", "qtpaths")]
        found += [f + "/bin/qtpaths" for f in self.folders_in("QT_ROOT_DIR")]
        for folder in self.library_folders():
            found += [folder + "/qt6/bin/qtpaths6", folder + "/qt6/bin/qtpaths"]
        return unique(p for p in found if p and self.allowed(p, os.X_OK))

    def qt_queries(self):
        """({name: value} of `qtpaths --query`, program) of the first that is Qt 6; ({}, "")."""

        def find():
            for program in self.qtpaths():
                said = self.said(program, "--query") or ""
                found = dict(line.split(":", 1) for line in said.splitlines() if ":" in line)
                if found.get("QT_VERSION", "").startswith("6."):
                    return found, program
            return {}, ""

        return self.once("qt", find)

    def private_qml(self):
        """The QML folders of the suite's private build of KDE Bigscreen UI, in every layout a
        build can have: lib/<triplet>/qml, lib64/qml, lib/qml."""
        prefix = self.data_home() + "/" + PRIVATE_PREFIX
        deep, flat = [], []
        for lib in self.list(prefix):
            if lib.startswith("lib"):
                flat.append(prefix + "/" + lib + "/qml")
                deep += [prefix + "/" + lib + "/" + sub + "/qml" for sub in self.list(prefix + "/" + lib)]
        return [f for f in deep + flat if self.is_dir(f)]

    def install_libdir(self):
        """The library folder a build made here uses under its prefix: the layout /usr has."""
        for triplet in self.triplets("/usr"):
            if self.exists("/usr/lib/" + triplet + "/libc.so.6"):
                return "lib/" + triplet
        wide = self.exists("/usr/lib64/libc.so.6") and self.resolve("/usr/lib64") != self.resolve("/usr/lib")
        return "lib64" if wide else "lib"

    def qt_folders(self, query, kind):
        """Qt's `kind` ("qml", "plugins") folders of the system and of every known prefix."""
        found = [self.qt_queries()[0].get(query, "")]
        found += [folder + "/qt6/" + kind for folder in self.library_folders()]
        found += [profile + "/lib/qt-6/" + kind for profile in self.profiles()]
        return unique(f for f in found if f.startswith("/") and self.is_dir(f))

    def qml_folders(self):
        """Where a screen's imports are looked for, in Qt's order."""
        named = self.folders_in("QML_IMPORT_PATH") + self.folders_in("QML2_IMPORT_PATH")
        return unique([*named, *self.private_qml(), *self.qt_folders("QT_INSTALL_QML", "qml")])

    def module(self, uri):
        """The folder of the QML module `uri` a screen would load, None when there is none."""
        for folder in self.qml_folders():
            path = folder + "/" + uri.replace(".", "/")
            if self.exists(path + "/qmldir"):
                return path
        return None

    # Plasma Bigscreen.

    def bigscreen(self):
        """{"session", "program", "shell"}: the pieces of an installed Bigscreen, "" when missing."""

        def find():
            session = self.first_data(SESSION_FILE)
            entry = desktop_entry(self.text(session)) if session else {}
            command = entry.get("TryExec") or entry.get("Exec", "").split(" ")[0]
            if command and not command.startswith("/"):
                command = self.which(command) or ""
            program = command if command and self.allowed(command, os.X_OK) else ""
            return {"session": session, "program": program, "shell": self.first_data(SHELL_PACKAGE)}

        return self.once("bigscreen", find)

    def first_data(self, name):
        return next((f + "/" + name for f in self.data_dirs() if self.exists(f + "/" + name)), "")


def desktop_entry(text):
    """The [Desktop Entry] of a .desktop file as a dict; what is not `Key=value` is passed over."""
    found, inside = {}, False
    for line in (text or "").splitlines():
        if line.startswith("["):
            inside = line.strip() == "[Desktop Entry]"
        elif inside and "=" in line and not line.startswith("#"):
            key, _, rest = line.partition("=")
            found.setdefault(key.strip(), rest.strip())
    return found


def incompatibilities(host, path):
    """Why the program or library at `path` cannot run here: [(code, what)], [] when nothing
    speaks against it. Read from the file and compared with this system; never run. A file that
    is not ELF (a script) has nothing to compare."""
    if bytes(host.data(path)[:4]) != b"\x7fELF":
        return []
    elf = host.elf(path)
    if elf is None:
        return [("binary.unreadable", "it is damaged or cut off")]
    return unlike(host, elf) or misfits(
        host, elf, from_origin(elf.search, host.resolve(path).rpartition("/")[0])
    )


def unlike(host, elf):
    """[(code, what)] when a program is for another processor, word size or C library than this
    system's own programs."""
    own = host.own_elf()
    if own is None:
        return [("binary.system-unknown", "this system's own programs could not be read to compare")]
    ours, theirs = (own.machine, own.bits, own.endianness), (elf.machine, elf.bits, elf.endianness)
    if ours != theirs:
        return [("binary.machine-mismatch", f"it is for {elf.machine} and this system runs {own.machine}")]
    if elf.interpreter:
        kinds = libc_kind(elf.interpreter), libc_kind(own.interpreter)
        if kinds[0] != kinds[1]:
            # Also with a compatibility layer such as gcompat installed.
            return [("binary.libc-mismatch", "it is for {} and this system has {}".format(*kinds))]
        if not host.exists(elf.interpreter):
            return [("binary.loader-missing", elf.interpreter + " is missing")]
    return []


# musl's loader is the C library, and takes itself for any library of these names.
MUSL_OWN = ("libc", "libpthread", "librt", "libm", "libdl", "libutil", "libxnet")


def misfits(host, elf, search=()):
    """[(code, what)]: what of the libraries a program needs is not here, or not in the version it
    needs. `search`: the folders the program itself names."""
    found = []
    musl = "ld-musl-" in elf.interpreter or any(name.startswith("libc.musl-") for name in elf.needed)
    for name in elf.needed:
        if musl and name.split(".")[0] in MUSL_OWN:
            continue
        library = host.library(name, search)
        if library is None:
            found.append(("binary.library-missing", name + " is not installed"))
            continue
        provider = host.elf(library)
        defined = provider.defines if provider else set()
        lacking = [v for v in elf.requires.get(name, []) if v not in defined]
        if defined and lacking:
            code = (
                "qt.private-api-tag" if any("PRIVATE_API" in v for v in lacking) else "binary.version-missing"
            )
            found.append((code, "{} has no {}".format(name, ", ".join(sorted(lacking)))))
    return found


def unpacked(host, folder):
    """Why something in an unpacked release cannot run here: [(code, what)] over every ELF file in
    `folder`, a folder of this computer. Nothing in it is run."""
    found = []
    for place, folders, names in os.walk(folder):
        folders.sort()
        for name in sorted(names):
            path = place + "/" + name
            if os.path.islink(path):
                continue
            with open(path, "rb") as file:
                data = file.read()
            if data[:4] != b"\x7fELF":
                continue
            elf = read_elf(data)
            if elf is None:
                found.append(("binary.unreadable", name + ": it is damaged or cut off"))
                continue
            wrong = unlike(host, elf) or misfits(host, elf, from_origin(elf.search, place))
            wrong = wrong or plugin_misfit(host, elf, qt_built_for(data))
            found += [(code, name + ": " + what) for code, what in wrong]
    return found


def plugin_misfit(host, elf, built):
    """[(code, what)] for a Qt or QML plugin built for Qt `built` ("6.12"; "" for anything else):
    Qt loads one of its own minor or an older one; one with private symbols only of its own."""
    have = host.library_version("libQt6Core.so.6")["value"] if built else None
    if not have:
        return []
    ours, theirs = ([int(part) for part in version.split(".")[:2]] for version in (have, built))
    if ours < theirs or ours[0] != theirs[0]:
        return [("qt.older-than-build", f"it was built for Qt {built} and this system has Qt {have}")]
    private = any("PRIVATE_API" in name for names in elf.requires.values() for name in names)
    if private and ours != theirs:
        return [("qt.private-api-tag", f"it uses private symbols of Qt {built}; this is Qt {have}")]
    return []


class Said:
    """What artifacts.json says of one build, in the shape of the file it describes. ValueError
    when it does not say all of it."""

    def __init__(self, entry):
        try:
            target = entry["target"]
            self.machine, self.bits = target["machine"], target["bits"]
            self.endianness, self.interpreter = target["endianness"], entry["loader"]
            self.requires = {need["soname"]: list(need["versions"]) for need in entry["needs"]}
            self.libc, self.libc_min = target["libc"]["kind"], target["libc"].get("min") or ""
            self.level = target.get("cpu_level") or ""
            self.qt_min = (entry.get("qt") or {}).get("min") or ""
        except (KeyError, TypeError, AttributeError) as error:
            raise ValueError(f"an entry without {error}") from None
        self.needed = list(self.requires)
        words = [self.machine, self.endianness, self.interpreter, self.libc, self.libc_min, self.level]
        words += [self.qt_min, *self.needed, *(v for names in self.requires.values() for v in names)]
        if not all(isinstance(word, str) for word in words):
            raise ValueError("an entry with something else than text")


def older(one, other):
    """Whether version `one` is older than `other`; an unknown one (None) always is."""
    numbers = [[int(part) for part in (leading_version(v) or "0").split(".")] for v in (one, other)]
    longest = max(len(n) for n in numbers)
    first, second = (n + [0] * (longest - len(n)) for n in numbers)
    return first < second


def unfit(host, entry):
    """Why the build that `entry` of artifacts.json describes does not fit: [(code, what)]."""
    said = Said(entry)
    wrong = unlike(host, said)
    if wrong:
        return wrong
    libc = host.once("libc", lambda: _libc(host))
    if said.libc != libc["kind"]["value"]:
        return [
            (
                "binary.libc-mismatch",
                "it is for {} and this system has {}".format(said.libc, libc["kind"]["value"]),
            )
        ]
    if said.libc_min and older(libc["version"]["value"], said.libc_min):
        have = libc["version"]["value"] or "an unknown version"
        return [
            ("binary.version-missing", f"it needs {said.libc} {said.libc_min} and this system has {have}")
        ]
    level = _cpu(host)["x86_64_level"]["value"] or "x86-64-v1"
    if said.level > level and said.machine == "x86_64":
        return [("binary.machine-mismatch", f"it is for {said.level} and this processor is {level}")]
    qt = host.library_version("libQt6Core.so.6")["value"]
    if said.qt_min and older(qt, said.qt_min):
        return [("qt.too-old", "it needs Qt {} and this system has {}".format(said.qt_min, qt or "none"))]
    return misfits(host, said)


# The sections --------------------------------------------------------------------------------

LEVELS = (
    ("x86-64-v2", "cx16 lahf_lm popcnt sse4_1 sse4_2 ssse3"),
    ("x86-64-v3", "avx avx2 bmi1 bmi2 f16c fma abm movbe xsave"),
    ("x86-64-v4", "avx512f avx512bw avx512cd avx512dq avx512vl"),
)


def _cpu(host):
    elf, program = host.own_elf(), host.python()
    kernel = None if host.root else machine_name(platform.machine())
    named = fact(elf.machine if elf else None, program, note="" if elf else "not an ELF file")
    machine = settle([named, fact(kernel, "uname")])
    flags = re.search(r"(?m)^(?:flags|Features)\s*:\s*(.*)$", host.text("/proc/cpuinfo") or "")
    features = sorted(flags[1].split()) if flags else None
    level = None
    if machine["value"] == "x86_64" and features:
        level = "x86-64-v1"
        for name, wanted in LEVELS:
            if not set(wanted.split()) <= set(features):
                break
            level = name
    return {
        "machine": machine,
        "bits": fact(elf.bits if elf else None, program),
        "endianness": fact(elf.endianness if elf else None, program),
        "features": fact(features, "/proc/cpuinfo"),
        "x86_64_level": fact(level, "/proc/cpuinfo", DERIVED),
    }


def _glibc_version(host, folder):
    found = []
    if not host.root:
        with contextlib.suppress(ValueError, OSError):  # another C library has no such name
            found.append(version_fact((os.confstr("CS_GNU_LIBC_VERSION") or "").split(" ")[-1], "confstr"))
    path = host.library("libc.so.6", [folder])
    elf = host.elf(path) if path else None
    defined = highest(elf.defines, "GLIBC_") if elf else None
    return settle([*found, fact(defined, f"the versions {path} defines", DERIVED)])


def _musl_version(host, loader):
    """musl's loader is its C library and says its version when started without a program. Under
    another root the loader is not run: the version is the one text in it that is one."""
    if not host.root:
        done = host.run([loader])
        said = re.search(r"(?m)^Version (\S+)", done[2]) if done else None
        if said:
            return version_fact(said[1], loader)
    texts = set(re.findall(rb"\x00(1\.\d+\.\d+)(?=\x00)", bytes(host.data(loader))))
    return fact(texts.pop().decode() if len(texts) == 1 else None, "the text in " + loader, DERIVED)


def _libc(host):
    loader = host.loader()
    kind = libc_kind(loader) if loader else None
    folder = host.resolve(loader).rpartition("/")[0] if loader else ""
    known = fact(None, note="no C library this probe can ask")
    if kind == "glibc":
        known = _glibc_version(host, folder)
    elif kind == "musl":
        known = _musl_version(host, loader)
    others = [
        f + "/" + n for f in ("/lib", "/lib64") for n in host.list(f) if n.startswith(("ld-linux", "ld-musl"))
    ]
    layers = sorted({libc_kind(p) for p in others} - {kind}) if kind else None
    runtime = next((n for n in ("libstdc++.so.6", "libc++.so.1") if host.library(n)), None)
    elf = host.elf(host.library(runtime)) if runtime else None
    return {
        "loader": fact(loader or None, host.python()),
        "kind": fact(kind, "the loader's name"),
        "version": known,
        "compat_layers": fact(layers, "/lib, /lib64", note="never a reason to accept a program for them"),
        "cxx_runtime": fact(runtime, "the library folders"),
        "glibcxx": fact(highest(elf.defines, "GLIBCXX_") if elf else None, runtime or "", DERIVED),
    }


def _libraries(host):
    folders = host.library_folders()
    named = "BIGSCREEN_SUITE_LIBDIRS" if host.libdirs is not None else "the loader's configuration"
    return {
        "search_path": fact(folders, named, DERIVED, note="the loader's cache chooses library by library"),
        "install_libdir": fact(host.install_libdir(), "the layout of /usr", DERIVED),
    }


def _module(host, uri):
    folder = host.module(uri)
    if folder is None:
        return {"present": fact(False, ", ".join(host.qml_folders()) or "no QML folder found")}
    built = ""
    for name in host.list(folder):
        if re.fullmatch(r"lib.*plugin\.so", name):
            built = built or qt_built_for(host.data(folder + "/" + name))
    info = dict(v.split("=", 1) for v in (host.text(folder + "/BUILD-INFO") or "").splitlines() if "=" in v)
    source = folder + "/kde-qmlmodule.version"
    return {
        "present": fact(True, folder),
        "folder": fact(folder, "the QML folders"),
        "version": version_fact(host.line(source), source),
        "built_for": settle(
            [
                version_fact(info.get("qt"), folder + "/BUILD-INFO"),
                fact(built or None, "the plugin's note", note="" if built else "no plugin says"),
            ]
        ),
        "commit": fact(info.get("commit") or None, folder + "/BUILD-INFO"),
    }


def _tool(host, *names):
    """Whether the first of these programs that exists does; a name with "/" is a full path."""
    found = [host.which(n) if "/" not in n else (n if host.exists(n) else None) for n in names]
    path = next(filter(None, found), None)
    return fact(path is not None, path or "PATH has no " + ", ".join(n for n in names if "/" not in n))


def _qt(host):
    queries, program = host.qt_queries()
    core = host.library("libQt6Core.so.6")
    elf = host.elf(core) if core else None
    tags = sorted(d for d in elf.defines if "PRIVATE_API" in d) if elf else []
    tool = version_fact(queries.get("QT_VERSION"), program)
    bins = queries.get("QT_INSTALL_BINS") or "/usr/lib/qt6/bin"
    plugins = host.folders_in("QT_PLUGIN_PATH") + host.qt_folders("QT_INSTALL_PLUGINS", "plugins")
    return {
        "qtpaths": fact(program or None, "PATH and the Qt folders"),
        "version": tool,
        "runtime_version": settle([host.library_version("libQt6Core.so.6"), tool]),
        "prefix": fact(queries.get("QT_INSTALL_PREFIX") or None, program),
        "private_api_tag": fact(tags[0] if tags else None, core or ""),
        "plugin_dirs": fact(unique(plugins), "qtpaths and the known prefixes"),
        "qml_import_dirs": fact(host.qml_folders(), "qtpaths and the known prefixes"),
        "wayland_client": fact(host.library("libQt6WaylandClient.so.6") is not None, "the library folders"),
        "tools": {
            "qml": _tool(host, "qml6", "qml-qt6", bins + "/qml"),
            "qdbus": _tool(host, "qdbus6", "qdbus-qt6", bins + "/qdbus"),
            "qsb": _tool(host, "qsb", bins + "/qsb"),
        },
        "modules": {uri.replace(".", "_"): _module(host, uri) for uri in MODULES},
    }


def _versioned(host, library, *command):
    """A program's version from the library it is built with, else what it says itself."""
    found = host.library_version(library)
    if found["confidence"] == UNKNOWN:
        said = re.search(r"\d+(\.\d+)+\S*", host.said(*command) or "")
        found = settle([version_fact(said[0] if said else "", " ".join(command)), found])
    return found


def _kde(host):
    pieces = host.bigscreen()
    missing = [n for n, path in pieces.items() if not path]
    entry = desktop_entry(host.text(pieces["session"])) if pieces["session"] else {}
    module = _module(host, "org.kde.bigscreen")
    lacking = [name for name in FRAMEWORKS if host.library(name) is None]
    kwin = host.which("kwin_wayland")
    layershell = host.library("libLayerShellQtInterface.so.6")
    return {
        "kf6": {
            "version": host.library_version("libKF6CoreAddons.so.6"),
            "missing": fact(lacking, "the library folders"),
        },
        "plasma": {"version": _versioned(host, "libkworkspace6.so.6", "plasmashell", "--version")},
        "kwin": {
            "wayland": fact(kwin is not None, kwin or "PATH"),
            "version": _versioned(host, "libkwin.so.6", "kwin_wayland", "--version"),
        },
        "layershellqt": {
            "present": fact(layershell is not None, layershell or "the library folders"),
            "version": host.library_version("libLayerShellQtInterface.so.6"),
        },
        "bigscreen": {
            "installed": fact(
                not missing,
                pieces["session"] or "the data folders",
                note="incomplete: no " + ", ".join(missing) if 0 < len(missing) < 3 else "",
            ),
            "session_file": fact(pieces["session"] or None, "the data folders"),
            "session_program": fact(pieces["program"] or None, pieces["session"]),
            "shell": fact(pieces["shell"] or None, "the data folders"),
            # Not the shell package's own Version: it says 0.1 in every release.
            "version": settle(
                [
                    version_fact(entry.get("X-KDE-PluginInfo-Version"), pieces["session"]),
                    module.get("version", fact(None)),
                ]
            ),
        },
        "tools": {"kscreen_doctor": _tool(host, "kscreen-doctor")},
    }


def _display(host, environ):
    """The Wayland socket an environment names, "" when it names none that exists."""
    name = environ.get("WAYLAND_DISPLAY", "")
    folder = environ.get("XDG_RUNTIME_DIR") or host.runtime_dir()
    path = name if name.startswith("/") else folder + "/" + name
    return path if name and host.exists(path) else ""


def _session(host):
    """Installed is files; running is a live session of this user. The user manager keeps the
    variables of a session that ended (with lingering on), so they count only while the display
    they name exists."""
    manager = host.manager_environment()
    asked = [(manager, "systemctl --user show-environment")] if manager is not None else []
    live = [(env, source) for env, source in asked if _display(host, env)] + host.shell_environments()
    if _display(host, host.environ):
        live.append((host.environ, "this environment"))
    running = [(e, s) for e, s in live if all(e.get(k) == v for k, v in MARKERS.items())]
    environ, source = (running or live or [({}, "")])[0]
    installed = all(host.bigscreen().values())
    if running:
        state = fact("bigscreen-running", source)
    elif not installed:
        state = fact("not-installed", "the data folders")
    elif live:
        state = fact("other-session-running", source)
    elif manager is not None or host.processes():
        state = fact("bigscreen-installed", "no live session of this user")
    else:
        state = fact(None, note="no user manager and no processes can be read from here")
    return {
        "state": state,
        "wayland_display": fact(_display(host, environ) or None, source),
        "desktop_session": fact(environ.get("DESKTOP_SESSION"), source),
        "id": fact(environ.get("XDG_SESSION_ID"), source),
        "runtime_dir": fact(host.runtime_dir() or None, "XDG_RUNTIME_DIR"),
        "in_session": fact(all(host.environ.get(k) == v for k, v in MARKERS.items()), "this environment"),
    }


def _at_least(version, wanted):
    return [int(part) for part in version.split(".")] >= wanted


def _compositor(host):
    kwin = _versioned(host, "libkwin.so.6", "kwin_wayland", "--version")["value"]
    source = "KWin's version; programs report the truth when they run"

    def since(*wanted):
        return fact(_at_least(kwin, list(wanted)) if kwin else None, source, DERIVED)

    return {"layer_shell": since(5, 20), "idle_notify": since(6), "eis": since(6, 1)}


def _bus_path(host):
    address = host.environ.get("DBUS_SESSION_BUS_ADDRESS", "")
    named = re.search(r"unix:(?:.*,)?(path|abstract)=([^,;]+)", address)
    if named:
        return ("\0" if named[1] == "abstract" else "") + named[2], "DBUS_SESSION_BUS_ADDRESS"
    path = host.runtime_dir() + "/bus"
    return (path, "XDG_RUNTIME_DIR") if host.runtime_dir() and host.exists(path) else ("", "")


def _bus_answers(host, path):
    """Whether the bus takes this user: the first line of D-Bus's own greeting, no message."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as bus:
            bus.settimeout(2)
            bus.connect(path if path.startswith("\0") else host.at(path))
            bus.sendall(b"\0AUTH EXTERNAL " + str(host.uid).encode().hex().encode() + b"\r\n")
            return bus.recv(64).startswith(b"OK")
    except OSError:
        return False


def _dbus(host):
    path, source = _bus_path(host)
    tools = ("busctl", "gdbus", "dbus-send")
    return {
        "session_bus": fact(path.replace("\0", "@") or None, source),
        "reachable": fact(_bus_answers(host, path) if path else None, path.replace("\0", "@")),
        "tools": dict(
            {name.replace("-", "_"): _tool(host, name) for name in tools},
            qdbus=_tool(host, "qdbus6", "qdbus-qt6", "qdbus"),
        ),
    }


def _media(host):
    runtime = host.runtime_dir()
    wire = next((n for n in host.processes().values() if n in ("wireplumber", "pipewire-media-")), None)
    said = re.search(r"\d+(\.\d+)+", host.said("pipewire", "--version") or "")
    render = [n for n in host.list("/dev/dri") if n.startswith("renderD")]
    tools = ("wpctl", "pw-dump", "pw-record", "pw-play", "pactl", "mpv", "ffmpeg")
    return {
        "pipewire": {
            "running": fact(host.exists(runtime + "/pipewire-0") if runtime else None, runtime),
            "version": fact(said[0] if said else None, "pipewire --version"),
        },
        "session_manager": fact(wire, "this user's processes"),
        "pulse": fact(host.exists(runtime + "/pulse/native") if runtime else None, runtime),
        "libpulse_simple": fact(host.library("libpulse-simple.so.0") is not None, "the library folders"),
        "vaapi": fact(any(host.allowed("/dev/dri/" + n) for n in render), "/dev/dri", DERIVED),
        "tools": {name.replace("-", "_"): _tool(host, name) for name in tools},
    }


def _portals(host):
    service = host.first_data("dbus-1/services/org.freedesktop.portal.Desktop.service")
    backends, interfaces = [], set()
    for folder in host.data_dirs():
        for name in host.list(folder + "/xdg-desktop-portal/portals"):
            if name.endswith(".portal"):
                backends.append(name[: -len(".portal")])
                text = host.text(folder + "/xdg-desktop-portal/portals/" + name) or ""
                interfaces.update(re.findall(r"org\.freedesktop\.impl\.portal\.(\w+)", text))
    source = "the data folders"
    return {
        "service": fact(bool(service), service or source),
        "backends": fact(unique(backends), source),
        "remote_desktop": fact("RemoteDesktop" in interfaces, source, DERIVED),
        "screen_cast": fact("ScreenCast" in interfaces, source, DERIVED),
        "inhibit": fact("Inhibit" in interfaces, source, DERIVED),
    }


def _flatpak(host):
    installed = _tool(host, "flatpak")
    if not installed["value"]:
        absent = fact(None, note="flatpak is not installed")
        return dict.fromkeys(("version", "user_ok", "flathub", "arch"), absent) | {"installed": installed}
    # Asked for them, Flatpak makes a person's own folders when there are none yet.
    mine = host.exists(host.data_home() + "/flatpak/repo")
    remotes = host.said("flatpak", "remotes", *([] if mine else ["--system"]), "--columns=name,url")
    user = host.run(["flatpak", "remotes", "--user", "--columns=name,url"]) if mine else None
    flathub = None if remotes is None else bool(re.search(r"(?m)^\S+\s+https://dl\.flathub\.org/", remotes))
    return {
        "installed": installed,
        "version": version_fact(
            (host.said("flatpak", "--version") or "").split(" ")[-1], "flatpak --version"
        ),
        "user_ok": fact(
            user[0] == 0 if user else None, "flatpak remotes --user", note="" if mine else "never used by you"
        ),
        "flathub": fact(flathub, "flatpak remotes"),
        "arch": fact(host.said("flatpak", "--default-arch") or None, "flatpak --default-arch"),
    }


def _groups(host):
    """{group id: name} from /etc/group."""
    rows = [line.split(":") for line in (host.text("/etc/group") or "").splitlines()]
    return {int(row[2]): row[0] for row in rows if len(row) > 3 and row[2].isdigit()}


def _access(host, path, real):
    """How this user may write to the device `path` (`real`: where it is on this computer)."""
    try:
        about = os.stat(real)
    except OSError:
        return "none"
    if not os.access(real, os.W_OK):
        return "none"
    if about.st_uid == host.uid:
        return "owner"
    if about.st_mode & 0o020 and about.st_gid in (os.getgid(), *os.getgroups()):
        return "group:" + _groups(host).get(about.st_gid, str(about.st_gid))
    return "acl"


def _uinput_rule(host):
    """(file, "uaccess" or "group:<name>") of the udev rule that opens /dev/uinput, ("", "")."""
    folders = ("/etc/udev/rules.d", "/run/udev/rules.d", "/usr/lib/udev/rules.d", "/lib/udev/rules.d")
    for folder in folders:
        for name in host.list(folder):
            for line in (host.text(folder + "/" + name) or "").splitlines():
                if "uinput" in line and not line.lstrip().startswith("#"):
                    group = re.search(r'GROUP="(\w+)"', line)
                    if "uaccess" in line or group:
                        return folder + "/" + name, "uaccess" if "uaccess" in line else "group:" + group[1]
    return "", ""


def _input(host):
    named = host.environ.get("BIGSCREEN_REMOTE_UINPUT", "")
    real = named or host.at("/dev/uinput")
    via = _access(host, "/dev/uinput", real)
    rule, grants = _uinput_rule(host)
    events = [n for n in host.list("/dev/input") if n.startswith("event")]
    said = host.environ.get("BIGSCREEN_REMOTE_GROUPS")
    names = _groups(host)
    groups = said.split() if said else [names.get(g, str(g)) for g in unique([os.getgid(), *os.getgroups()])]
    return {
        "uinput": {
            "node": fact(os.path.exists(real), named or "/dev/uinput"),
            "writable": fact(via != "none", named or "/dev/uinput"),
            "via": fact(via, named or "/dev/uinput"),
            "rule": fact(rule or None, "the udev rules"),
            "rule_grants": fact(grants or None, rule),
        },
        "groups": fact(groups, "BIGSCREEN_REMOTE_GROUPS" if said else "getgroups"),
        "evdev_readable": fact(any(host.allowed("/dev/input/" + n) for n in events), "/dev/input"),
        "libei": fact(host.library("libei.so.1") is not None, "the library folders"),
    }


CEC_ADAPTERS = {"2548:1001", "2548:1002"}  # Pulse-Eight, the USB adapters libcec drives


def _cec(host):
    kernel = ["/dev/" + n for n in host.list("/dev") if re.fullmatch(r"cec\d+", n)]
    usb = "/sys/bus/usb/devices/"
    ids = [host.line(usb + n + "/idVendor") + ":" + host.line(usb + n + "/idProduct") for n in host.list(usb)]
    adapters = sorted(set(ids) & CEC_ADAPTERS)
    serial = ["/dev/" + n for n in host.list("/dev") if n.startswith("ttyACM")]
    library = None
    for folder in host.library_folders():
        for name in host.list(folder):
            found = re.fullmatch(r"libcec\.so\.(\d+)", name)
            library = library or (found[1] if found else None)
    client, control = _tool(host, "cec-client"), _tool(host, "cec-ctl")
    through_kernel = control["value"] and any(host.allowed(n, os.R_OK | os.W_OK) for n in kernel)
    through_usb = client["value"] and adapters and any(host.allowed(n, os.R_OK | os.W_OK) for n in serial)
    return {
        "kernel_adapters": fact(kernel, "/dev"),
        "usb_adapters": fact(adapters, "/sys/bus/usb/devices"),
        "serial": fact(serial, "/dev"),
        "libcec": fact(library, "the library folders"),
        "tools": {"cec_client": client, "cec_ctl": control},
        "usable": fact(bool(through_kernel or through_usb), "the adapters and their tools", DERIVED),
    }


def _wheel_platforms(machine, kind, version):
    """The platform tags of the wheels a Python here can install, the most specific first."""
    parts = [int(part) for part in version.split(".")[:2]] if version else []
    if len(parts) < 2 or kind not in ("glibc", "musl"):
        return None
    name, lowest = ("manylinux", 5 if machine in ("x86_64", "i386") else 17)
    if kind == "musl":
        name, lowest = "musllinux", 0
    machine = "i686" if machine == "i386" else machine
    return [f"{name}_{parts[0]}_{n}_{machine}" for n in range(parts[1], lowest - 1, -1)]


def _python(host):
    libc = _libc(host)
    if host.root:
        program = host.which("python3")
        number = re.search(r"python(3\.\d+)$", host.resolve(program)) if program else None
        version = fact(number[1] if number else None, program or "PATH", DERIVED, note="from the file's name")
        own = host.resolve(program).rpartition("/bin/")[0] if program else ""
        folders = [p + lib for p in unique([own, *host.prefixes()]) for lib in ("/lib", "/lib64")]
        homes = [f + "/" + n for f in folders for n in host.list(f) if re.fullmatch(r"python3(\.\d+)?", n)]
        homes += [h + "/" + n for h in homes for n in ("site-packages", "dist-packages")]
        source = "the library folders"

        def importable(name):
            return any(host.exists(h + "/" + name) or host.exists(h + "/" + name + ".py") for h in homes)

        headers = [f for f in host.list("/usr/include") if f.startswith("python3")]
        header = any(host.exists("/usr/include/" + f + "/Python.h") for f in headers)
        managed = any(host.exists(h + "/EXTERNALLY-MANAGED") for h in homes)
        own_typing = [h + "/typing.py" for h in homes if number and h.endswith("/" + number[0])]
        texts = [(text, path) for path in own_typing if (text := host.text(path)) is not None]
        has = [(re.search(r"^def no_type_check_decorator\b", text, re.M) is not None, p) for text, p in texts]
        decorator = fact(*has[0]) if has else fact(None, note="no typing.py of this Python was found")
    else:
        program, source = sys.executable, "this Python"
        version = fact(platform.python_version(), source)

        def importable(name):
            return importlib.util.find_spec(name) is not None

        header = os.path.exists(os.path.join(sysconfig.get_config_var("INCLUDEPY") or "", "Python.h"))
        managed = os.path.exists(os.path.join(sysconfig.get_path("stdlib"), "EXTERNALLY-MANAGED"))
        decorator = fact(hasattr(typing, "no_type_check_decorator"), source)
    real = host.resolve(program) if program else ""
    others = [f"python3.{n}" for n in range(9, 20)]
    tags = _wheel_platforms(host.machine(), libc["kind"]["value"], libc["version"]["value"])
    return {
        "executable": fact(program, source),
        "version": version,
        "venv": fact(importable("venv") and importable("ensurepip"), source),
        "wheel_platforms": fact(tags, "the C library", DERIVED),
        "externally_managed": fact(managed, source),
        "store_path": fact(real.startswith(("/nix/store/", "/gnu/store/")), real),
        "others": fact([n for n in others if host.which(n)], "PATH"),
        "headers": fact(header, source),
        # What dbus-next 0.2.3 imports and Python 3.15 no longer has.
        "typing": {"no_type_check_decorator": decorator},
        "modules": {name: fact(importable(name), source) for name in ("aiohttp", "dbus_next", "evdev")},
    }


def service_dir(host, pid):
    """The folder a runsvdir watches: the first argument that is no option."""
    words = (host.text("/proc/" + pid + "/cmdline") or "").split("\0")[1:]
    folder = next((word for word in words if word and not word.startswith("-")), "")
    return folder if folder.startswith("/") else None


def _init(host):
    folders = (
        ("/run/systemd/system", "systemd"),
        ("/run/openrc", "openrc"),
        ("/run/dinitctl", "dinit"),
        ("/run/runit", "runit"),
        ("/run/s6", "s6"),
        ("/run/s6-rc", "s6"),
    )
    system = next((fact(name, path) for path, name in folders if host.exists(path)), None)
    if system is None:
        system = fact(host.line("/proc/1/comm") or None, "/proc/1/comm", DERIVED)
    names = set(host.processes().values())
    if host.manager_environment() is not None:
        manager = fact("systemd", "systemctl --user show-environment")
    elif host.said("dinitctl", "--user", "list") is not None:
        manager = fact("dinit", "dinitctl --user list")
    elif "runsvdir" in names:
        manager = fact("runit", "this user's processes")
    elif system["value"] == "systemd" and host.which("systemctl"):
        manager = fact(None, note="systemctl --user does not answer from here (a login over ssh or su?)")
    else:
        manager = fact("none", "no user service manager answers")
    watched = [
        n for n in (service_dir(host, pid) for pid, n in host.processes().items() if n == "runsvdir") if n
    ]
    systemd = manager["value"] == "systemd"
    target = host.run(["systemctl", "--user", "is-active", "graphical-session.target"]) if systemd else None
    user = host.environ.get("USER") or host.environ.get("LOGNAME") or ""
    timers = {"systemd": "systemd-timer", None: None}.get(manager["value"], "none")
    return {
        "system": system,
        "user_manager": manager,
        "service_dir": fact(watched[0] if watched else None, "runsvdir's command line"),
        "graphical_target": fact(
            target[1].strip() == "active" if target else None, "systemctl --user is-active"
        ),
        "plasma_target": fact(
            host.exists("/usr/lib/systemd/user/plasma-workspace.target"), "/usr/lib/systemd/user"
        ),
        "linger": fact(
            host.exists("/var/lib/systemd/linger/" + user) if user else None, "/var/lib/systemd/linger"
        ),
        "logind": fact(host.exists("/run/systemd/seats"), "/run/systemd/seats"),
        "autostart": fact(host.which("plasmashell") is not None, "plasmashell", DERIVED),
        "timers": fact(timers, "the user service manager", DERIVED),
        "cron": _tool(host, "crontab"),
    }


# Every package manager by its program: (name reported, programs, the question "whose file is it").
MANAGERS = (
    ("apt", ("apt", "apt-get"), ("dpkg", "-S")),
    ("dnf", ("dnf", "dnf5"), ("rpm", "-qf")),
    ("zypper", ("zypper",), ("rpm", "-qf")),
    ("apk", ("apk",), ("apk", "info", "--who-owns")),
    ("pacman", ("pacman",), ("pacman", "-Qo")),
    ("xbps", ("xbps-install",), ("xbps-query", "-o")),
    ("portage", ("emerge",), ("qfile", "-q")),
    ("rpm-ostree", ("rpm-ostree",), ("rpm", "-qf")),
    ("nix", ("nix", "nix-env"), ()),
    ("guix", ("guix",), ()),
    ("eopkg", ("eopkg",), ()),
    ("swupd", ("swupd",), ()),
    ("slackpkg", ("slackpkg",), ()),
)
IMAGE_TOOLS = ("bootc", "transactional-update")


def _owner(host, managers, path):
    """(the package manager that says it installed `path`, its question; whether any answered)."""
    answered = False
    for name, _, question in MANAGERS:
        if name in managers and question:
            done = host.run([*question, path])
            if done and done[0] == 0 and done[1].strip():
                return name, " ".join(question), True
            answered = answered or done is not None
    return None, "", answered


def _base(host, managers):
    """The package manager this system is made with, whoever made Bigscreen: with several (Fedora
    packages apt), the one that installed python3."""
    if len(managers) > 1:
        name, question, _ = _owner(host, managers, host.resolve(host.python()))
        if name:
            return fact(name, question)
    return fact(managers[0] if managers else None, "the first one found", DERIVED)


def _primary(host, managers, base):
    """The package manager Bigscreen came from: the one that says it owns the session's file."""
    session = host.bigscreen()["session"]
    if not session:
        return dict(base, note="no Bigscreen to ask about")
    if host.resolve(session).startswith("/nix/store/"):
        return fact("nix", host.resolve(session))
    if host.resolve(session).startswith("/gnu/store/"):
        return fact("guix", host.resolve(session))
    name, question, answered = _owner(host, managers, session)
    if name:
        return fact(name, question)
    if answered or not managers:
        return fact("source", session, DERIVED, note="no package manager here says it installed Bigscreen")
    return dict(base, note="none could be asked about " + session)


def _flag(host, path, bit):
    """Whether the file system of `path` is mounted with a flag; None when that cannot be read."""
    try:
        return bool(os.statvfs(host.at(path)).f_flag & bit)
    except OSError:
        return None


def _system_kind(host, usr_read_only):
    for path, kind in (("/etc/NIXOS", "nixos"), ("/etc/guix/channels.scm", "guix-system")):
        if host.exists(path):
            return fact(kind, path)
    if host.exists("/run/ostree-booted"):
        kind = "bootc" if host.which("bootc") and not host.which("rpm-ostree") else "ostree"
        return fact(kind, "/run/ostree-booted")
    if host.which("transactional-update"):
        return fact("transactional", "transactional-update", DERIVED)
    if usr_read_only:
        return fact("image", "/usr is mounted read-only", DERIVED)
    return fact("mutable" if usr_read_only is False else None, "/usr")


def _packaging(host):
    managers = [name for name, tools, _ in MANAGERS if any(host.which(tool) for tool in tools)]
    release = "/etc/os-release" if host.exists("/etc/os-release") else "/usr/lib/os-release"
    rows = [line.split("=", 1) for line in (host.text(release) or "").splitlines() if "=" in line]
    names = {key.strip(): rest.strip().strip("\"'") for key, rest in rows if not key.startswith("#")}
    read_only = _flag(host, "/usr", os.ST_RDONLY)
    etc = _flag(host, "/etc", os.ST_RDONLY)
    installed = re.findall(r"(?m)^Package: (\S+)$", host.text("/var/lib/dpkg/status", 1 << 26) or "")
    # KDE neon's own packages of KDE Frameworks (kf6-kcoreaddons), or Debian's (libkf6coreaddons6).
    naming = None
    if "apt" in managers:
        naming = "deb-debian" if installed and not any(n.startswith("kf6-") for n in installed) else "deb"
    base = _base(host, managers)
    return {
        "managers": fact(managers, "PATH"),
        "image_tools": fact([n for n in IMAGE_TOOLS if host.which(n)], "PATH"),
        "primary": _primary(host, managers, base),
        "base": base,
        "deb_names": fact(naming, "/var/lib/dpkg/status", DERIVED),
        "elevate": fact(next((n for n in ("sudo", "doas") if host.which(n)), "none"), "PATH"),
        "user_tool": fact(
            next((n for n in ("usermod", "adduser") if _admin(host, n)), None), "the system's programs"
        ),
        "system_kind": _system_kind(host, read_only),
        "usr_writable": fact(None if read_only is None else not read_only, "statvfs /usr"),
        "etc_writable": fact(None if etc is None else not etc, "statvfs /etc"),
        "home_noexec": fact(
            _flag(host, host.environ.get("HOME") or "/", getattr(os, "ST_NOEXEC", 8)), "statvfs"
        ),
        "os_release": {
            key.lower(): fact(names.get(key), release, note="for wording only")
            for key in ("ID", "ID_LIKE", "VERSION_ID", "VARIANT_ID", "PRETTY_NAME")
        },
    }


def _admin(host, name):
    """A program for root, which an ordinary user's PATH may leave out."""
    return host.which(name) or any(host.exists(f + "/" + name) for f in ("/usr/sbin", "/sbin"))


def _security(host):
    enforce = host.line("/sys/fs/selinux/enforce")
    context = host.line("/proc/self/attr/current").rstrip("\0")
    mode = {"1": "enforcing", "0": "permissive"}.get(enforce, "disabled")
    execute = True if mode != "enforcing" or "unconfined_t" in context else None
    return {
        "selinux": fact(mode, "/sys/fs/selinux/enforce"),
        "selinux_exec": fact(execute, "the user's own domain", DERIVED, note=context),
        "apparmor": fact(host.line("/sys/module/apparmor/parameters/enabled") == "Y", "/sys/module/apparmor"),
    }


def _build(host):
    """What building a component here needs."""
    config = []
    for folder in host.library_folders():
        config += [n for n in host.list(folder + "/cmake") if n in ("Qt6", "LayerShellQt", "ECM")]
    shared = [p + "/share" for p in host.prefixes()]
    config += [n for f in shared for n in host.list(f) if n == "ECM"]
    return {
        "cmake": _tool(host, "cmake"),
        "cc": _tool(host, "cc", "gcc", "clang"),
        "cxx": _tool(host, "c++", "g++", "clang++"),
        "git": _tool(host, "git"),
        # The C library's and Linux's, which a compiler's package does not always bring.
        "system_headers": fact(
            all(host.exists("/usr/include/" + name) for name in ("stdio.h", "linux/input.h")), "/usr/include"
        ),
        "cmake_packages": fact(unique(config), "the library folders"),
    }


SECTIONS = {
    "cpu": _cpu,
    "libc": _libc,
    "libraries": _libraries,
    "qt": _qt,
    "kde": _kde,
    "session": _session,
    "compositor": _compositor,
    "dbus": _dbus,
    "media": _media,
    "portals": _portals,
    "flatpak": _flatpak,
    "input": _input,
    "cec": _cec,
    "python": _python,
    "init": _init,
    "packaging": _packaging,
    "security": _security,
    "build": _build,
}


# The report ----------------------------------------------------------------------------------


def chosen(only):
    names = [name.strip() for name in (only or "").split(",") if name.strip()]
    for name in names:
        if name not in SECTIONS:
            raise ProbeError("unknown section {!r}; choose from {}".format(name, ", ".join(SECTIONS)))
    return names or list(SECTIONS)


def _whole(item):
    """Whether `item` is a section of a report: facts, or named groups of them."""
    if not isinstance(item, dict):
        return False
    if "confidence" in item and "value" in item:
        others = item.get("alternatives", [])
        words = [item["confidence"], item.get("source", ""), item.get("note", "")]
        return isinstance(others, list) and all(isinstance(w, str) for w in [*words, *others])
    return all(_whole(inner) for inner in item.values())


def _stand_in(path, names):
    try:
        with open(path, encoding="utf-8") as file:
            report = json.load(file)
        if report["schema"] != SCHEMA:
            raise ProbeError("{}: schema {} is not {}".format(path, report["schema"], SCHEMA))
        errors = report.setdefault("context", {}).setdefault("errors", [])
        if not isinstance(errors, list) or not _whole(report["facts"]):
            raise ValueError("not a report of this probe")
        report["facts"] = {name: report["facts"][name] for name in names if name in report["facts"]}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as error:
        if isinstance(error, ProbeError):
            raise
        raise ProbeError(f"BIGSCREEN_PROBE_FACTS: {path}: {error}") from None
    return report


# What changes while a computer runs, or with whoever is logged in: never taken from a cache.
LIVE = ("session", "compositor", "dbus", "media", "flatpak", "input", "cec", "init")
# What a package manager changes whenever it installs, updates or removes something.
DATABASES = (
    "/var/lib/dpkg/status",
    "/var/lib/rpm",
    "/usr/lib/sysimage/rpm",
    "/usr/lib/sysimage/rpm/rpmdb.sqlite",
    "/lib/apk/db/installed",
    "/usr/lib/apk/db/installed",
    "/var/lib/pacman/local",
    "/var/db/xbps",
    "/var/db/pkg",
    "/nix/var/nix/profiles",
    "/run/current-system",
    "/run/ostree-booted",
)


def cache_key(host):
    """What a cached report is good for: this start of this computer, this probe, this environment,
    and the system's files as they are now."""
    session = host.first_data(SESSION_FILE)
    paths = ["/etc/os-release", "/usr/lib/os-release", "/etc/ld.so.cache", *DATABASES, session]
    paths += [host.python(), host.loader(), host.data_home() + "/" + PRIVATE_PREFIX]
    paths += [host.library(name) or name for name in ("libQt6Core.so.6", "libKF6CoreAddons.so.6")]
    # A program or library that comes or goes changes its folder.
    paths += [*host.folders_in("PATH"), *host.library_folders()]
    files = {}
    for path in unique(p for p in paths if p.startswith("/")):
        real = host.resolve(path)
        try:
            about = os.stat(host.at(path))
            files[path] = [real, about.st_mtime_ns, about.st_size, about.st_ino]
        except OSError:
            files[path] = [real]
    environ = {n: v for n, v in host.environ.items() if n not in ("_", "SHLVL", "PWD", "OLDPWD")}
    known = [PROBE_VERSION, sys.version, host.line("/proc/sys/kernel/random/boot_id"), host.libdirs]
    text = json.dumps([known, host.uid, environ, files], sort_keys=True)
    return hashlib.sha256(text.encode("utf-8", "surrogateescape")).hexdigest()


def cache_file(environ):
    named = environ.get("XDG_CACHE_HOME", "")
    folder = named if named.startswith("/") else environ.get("HOME", "") + "/.cache"
    return folder + "/bigscreen-suite/probe.json"


def _cached(path, key):
    """The sections kept in the cache for `key`; {} when it is for something else or garbled."""
    try:
        with open(path, encoding="utf-8") as file:
            kept = json.load(file)
        good = kept["key"] == key and isinstance(kept["facts"], dict) and _whole(kept["facts"])
        return {n: f for n, f in kept["facts"].items() if n in SECTIONS and n not in LIVE} if good else {}
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return {}


def _keep(path, key, facts):
    """Write the cache in one step; a folder that cannot be written is no reason to fail."""
    part = f"{path}.{os.getpid()}"
    with contextlib.suppress(OSError):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as file:
            json.dump({"key": key, "facts": facts}, file)
        os.replace(part, path)


def report(environ, only=None, libdirs=None, make=Host, cache=None):
    """The probe's report (schema 1) of the sections named in `only` ("cpu,qt"), all by default.
    `cache`: a file to take what cannot have changed from, and to keep it in."""
    names = chosen(only)
    if environ.get("BIGSCREEN_PROBE_FACTS"):
        return _stand_in(environ["BIGSCREEN_PROBE_FACTS"], names)
    host = make(environ, libdirs)
    key = cache_key(host) if cache else ""
    kept = _cached(cache, key) if cache else {}
    facts = {}
    for name in names:
        if name in kept:
            facts[name] = kept[name]
            continue
        try:
            facts[name] = SECTIONS[name](host)
        except Exception as error:  # a surprise in one section never hides the others
            host.errors.append(f"{name}: {type(error).__name__}: {error}")
            facts[name] = {}
    new = [name for name in names if name not in kept and name not in LIVE]
    if cache and new and not host.errors:
        _keep(cache, key, {**kept, **{name: facts[name] for name in new}})
    now = datetime.datetime.now(datetime.timezone.utc)
    return {
        "schema": SCHEMA,
        "probe_version": PROBE_VERSION,
        "generated": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "context": {
            "root_override": host.root or None,
            "user": host.environ.get("USER") or str(host.uid),
            "errors": host.errors,
            "cached": [name for name in names if name in kept],
        },
        "facts": facts,
    }


def flat(facts, prefix=""):
    """[(dotted path, fact)] of a report's facts."""
    found = []
    for name, item in facts.items():
        if "confidence" in item and "value" in item:
            found.append((prefix + name, item))
        else:
            found += flat(item, prefix + name + ".")
    return found


def describe(found):
    """The report for a person: one fact per line, how sure, and from where."""
    lines = []
    for path, item in flat(found["facts"]):
        said = item["value"]
        if isinstance(said, list):
            more = [f"and {len(said) - 8} more"] if len(said) > 8 else []
            said = ", ".join([str(v) for v in said[:8]] + more) or "none"
        elif isinstance(said, bool):
            said = "yes" if said else "no"
        line = "{}: {}".format(path, "unknown" if said is None else said)
        about = [] if item["confidence"] in (EXACT, UNKNOWN) else [item["confidence"]]
        about += ["not " + other for other in item.get("alternatives", [])] + [item.get("note") or ""]
        about = "; ".join(filter(None, about))
        lines.append(line + (f"  ({about})" if about else ""))
    lines += [f"error: {error}" for error in found.get("context", {}).get("errors", [])]
    return lines


def main(argv=None, environ=None, out=print):
    parser = argparse.ArgumentParser(description="What this computer has for the Plasma Bigscreen Suite.")
    parser.add_argument("--json", action="store_true", help="the report as JSON (schema 1)")
    parser.add_argument("--only", metavar="a,b", help="only these sections: " + ", ".join(SECTIONS))
    parser.add_argument(
        "--cache",
        metavar="FILE",
        nargs="?",
        const="",
        help="keep what does not change while the computer runs in FILE (in your cache folder), and use it",
    )
    options = parser.parse_args(argv)
    environ = os.environ if environ is None else environ
    cache = cache_file(environ) if options.cache == "" else options.cache
    try:
        found = report(environ, options.only, cache=cache)
    except ProbeError as error:
        print(f"probe: {error}", file=sys.stderr)
        return 2
    for line in [json.dumps(found, indent=2)] if options.json else describe(found):
        out(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
