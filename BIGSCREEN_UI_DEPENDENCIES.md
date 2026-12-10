# Bigscreen UI adoption: dependency strategy

How the suite gets `org.kde.bigscreen.ui`, which revision, how screens find it, and what happens when it is missing. The library itself is described in [BIGSCREEN_UI_AUDIT.md](BIGSCREEN_UI_AUDIT.md); the work that depends on this is in [BIGSCREEN_UI_MIGRATION_PLAN.md](BIGSCREEN_UI_MIGRATION_PLAN.md). Earlier dependency notes for the suite are in [DEPENDENCY_REVIEW.md](DEPENDENCY_REVIEW.md).

## The pin

One revision for the whole suite:

| | |
|---|---|
| Repository | `https://invent.kde.org/libraries/bigscreen-ui.git` |
| Commit | `ef7d939b8de6485ae2a64a7bce21182cd7991df6` |
| Version it reports | 0.1.0 (`kde-qmlmodule.version` in the installed module) |
| Minimum Qt | 6.11.0 |
| Minimum KDE Frameworks | 6.14.0 (Kirigami, KColorScheme, KConfig, KCoreAddons; KI18n for translations) |

Until the installer reads it, this table is the central record. The first implementation step (plan, step 0) puts it in `versions.toml` as a new top-level table, which today's parser ignores (`versions.load()` reads `schema`, `organization` and `repositories` only), so televisions with an older suite release keep reading the file:

```toml
# A library some screens need at run time. Not a repository the suite installs a release of:
# `doctor` checks for it and `install` says how to get it.
[libraries.bigscreen-ui]
url = "https://invent.kde.org/libraries/bigscreen-ui.git"
commit = "ef7d939b8de6485ae2a64a7bce21182cd7991df6"
version = "0.1.0"
qt = "6.11.0"
kf = "6.14.0"
```

Moving the pin is a pull request to this repository that changes the commit, re-runs [BIGSCREEN_UI_TESTING.md](BIGSCREEN_UI_TESTING.md) for every adopted screen, and updates the tracker. No repository carries a pin of its own; Flimmer's submodule is the one exception and is covered below.

## Where the module comes from

In this order, on every television:

1. **The distribution's package**, when there is one. On 10 December 2026 Alpine, Fedora Rawhide, Void and openmamba package 0.1.0 and KDE neon carries it in its testing and unstable editions; the user edition, which the televisions run, does not: `apt-cache policy bigscreen-ui` finds nothing on the test television after its update to Qt 6.12.0.
2. **A build of the pinned commit installed for the whole system** by the television's owner, with root, where there is no package. This is the owner's chosen path and the state of the test television since 10 December 2026. Commands below.
3. **A build of the pinned commit in a private prefix**, without root, as the fallback where the owner cannot or does not want to install into `/usr`. Screens are pointed at it through `QML_IMPORT_PATH`. Commands below.

The suite's installer (`get.sh`, `bigscreen-suite install`) keeps its rule: it runs nothing as root and changes nothing of Plasma or the system. It does not build or install the library. It checks for it and prints what to do, the way it prints the steps for the `input` group today (`components.py`). Concretely:

- `bigscreen-suite doctor` gains one finding: for each installed component whose screen needs the module, look for `org/kde/bigscreen/ui/qmldir` in the private prefix (below) and in Qt's QML directory (`qtpaths6 --query QT_INSTALL_QML`), compare `kde-qmlmodule.version` with the pin's version, and compare the runtime Qt (`doctor.runtime_qt`, which exists) with the pin's minimum. Missing or too old is a WARNING naming the screen that will not open and the exact commands of path 1, 2 or 3. It is not a PROBLEM: every service keeps working.
- `bigscreen-suite install` prints the same finding at the end of an install. It never fails an install for it.
- Each component's own installer warns in the same words when its screen needs the module, exactly as `bigscreen-remote`'s `install.sh` warns today when `qml6` is missing.

### Why not ship a built plugin

The module is a native plugin. A copy built by the suite would have to match the television's architecture and be no newer than its Qt, and its ahead-of-time compiled QML refers to private Qt symbols (below). The suite's services that ship binaries (Glance, Ambient, Assist) already carry that burden with a build-from-source fallback; adding a second such artefact for a library that distributions are starting to package is not worth it. A build on the television, or the distribution's package, always matches.

## Import path

| Where the module is | What a screen needs |
|---|---|
| Qt's own QML directory (paths 1 and 2) | Nothing. `qml6` and every Qt program find it |
| A private prefix (path 3) | `QML_IMPORT_PATH=<prefix>/lib/<triplet>/qml` in the screen's environment, or `qml6 -I <that directory>` |

The private prefix has one fixed place so that launchers, `doctor` and tests agree: `${XDG_DATA_HOME:-$HOME/.local/share}/bigscreen-suite/bigscreen-ui` (its QML directory is `lib/<triplet>/qml` under it; `<triplet>` is `x86_64-linux-gnu` or `aarch64-linux-gnu` on Debian-family systems). Launchers add it to `QML_IMPORT_PATH` only when that directory exists; a television with the system module needs no environment at all. Launchers that change: `bigscreen-remote`'s settings tile and `settings_app.py`, `bigscreen-bridge`'s `bigscreen-status/run.sh`.

When both exist, the private prefix wins (Qt searches `QML_IMPORT_PATH` first). That is deliberate: it is the pinned commit.

## Building the pinned commit

### Packages needed (KDE neon and Ubuntu names)

`cmake` (3.30 or newer), `g++`, `git`, `gettext`, `kf6-extra-cmake-modules`, `qt6-base-dev`, `qt6-declarative-dev`, `kf6-kirigami-dev`, `kf6-ki18n-dev`, `kf6-kcolorscheme-dev`, `kf6-kcoreaddons-dev` (`kf6-kconfig-dev` comes with KColorScheme's). At run time: the matching libraries and `qml6-module-org-kde-kirigami`, which Plasma Bigscreen already has.

### Path 2: for the whole system (needs root for the last step)

```sh
sudo apt install cmake g++ git gettext kf6-extra-cmake-modules qt6-base-dev qt6-declarative-dev \
    kf6-kirigami-dev kf6-ki18n-dev kf6-kcolorscheme-dev kf6-kcoreaddons-dev
git clone https://invent.kde.org/libraries/bigscreen-ui.git
git -C bigscreen-ui checkout ef7d939b8de6485ae2a64a7bce21182cd7991df6
cmake -S bigscreen-ui -B bigscreen-ui/build -DCMAKE_BUILD_TYPE=RelWithDebInfo \
    -DCMAKE_INSTALL_PREFIX=/usr -DKDE_INSTALL_USE_QT_SYS_PATHS=ON -DBUILD_TESTING=OFF
cmake --build bigscreen-ui/build -j4
sudo cmake --install bigscreen-ui/build
```

Keep `bigscreen-ui/build/install_manifest.txt`: these files belong to no package. Before installing a distribution package of the library later, remove them (`sudo xargs rm -f < install_manifest.txt`), or the package manager will report a conflict.

Status: **done on the test television, 10 December 2026**, against Qt 6.12.0 and KDE Frameworks 6.32.0. The development packages were installed by the owner; the build was made without root in `~/src/bigscreen-suite/bsui-system-build` (`-DCMAKE_INSTALL_PREFIX=/usr -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF`; with the distribution's ECM, `/usr` as prefix puts the module in Qt's own QML directory without the explicit option), staged with `DESTDIR` and checked offscreen, then installed by the owner with `sudo cmake --install`. 77 files: the module in `/usr/lib/x86_64-linux-gnu/qt6/qml/org/kde/bigscreen/ui` and translations in `/usr/share/locale`; none of those paths existed before. `qml6` now finds the module with no environment, and the audit's 14 pattern tests pass against it. That build directory holds the `install_manifest.txt` and must be kept.

### Path 3: private prefix, no root, development packages installed

```sh
prefix=${XDG_DATA_HOME:-$HOME/.local/share}/bigscreen-suite/bigscreen-ui
cmake -S bigscreen-ui -B bigscreen-ui/build -DCMAKE_BUILD_TYPE=RelWithDebInfo \
    -DCMAKE_INSTALL_PREFIX="$prefix" -DKDE_INSTALL_USE_QT_SYS_PATHS=OFF \
    -DCMAKE_SKIP_INSTALL_RPATH=ON -DBUILD_TESTING=OFF
cmake --build bigscreen-ui/build -j4
cmake --install bigscreen-ui/build
```

Status: **run on the test television, 10 December 2026**, against Qt 6.12.0 and KDE Frameworks 6.32.0, into the shared test prefix `~/src/bigscreen-suite/bsui-prefix` (76 files, 72 MB with debug information; configure 2 s, build 1 min 18 s at `-j4`). The import proof and the 14 pattern tests pass against it. It is the fallback and the copy implementers may point `QML_IMPORT_PATH` at; it wins over the system install when set.

### Path 3 without the development packages (what run 1 did; historical, not repeated after the update)

On 10 December 2026, before the television's update (KDE neon 24.04, Qt 6.11.1, KDE Frameworks 6.31.0, CMake 3.30.5, GCC 13.3.0), the development packages and gettext were absent and there was no root. This worked:

```sh
cd ~/src/bigscreen-suite/bsui-foundation
git clone https://invent.kde.org/libraries/bigscreen-ui.git
git -C bigscreen-ui checkout ef7d939b8de6485ae2a64a7bce21182cd7991df6

# Development files of the installed library versions, unpacked privately. Nothing is installed.
mkdir -p debs sysroot hosttools && cd debs
for p in kf6-kirigami kf6-ki18n kf6-kcolorscheme kf6-kconfig kf6-kcoreaddons; do
    apt-get download "$p-dev=$(dpkg-query -W -f='${Version}' "$p")"
done
apt-get download gettext
for d in kf6-*-dev_*.deb; do dpkg -x "$d" ../sysroot; done
dpkg -x gettext_*.deb ../hosttools
cd ..

# The CMake files in the -dev packages name files that the runtime packages own: link them in.
L=sysroot/usr/lib/x86_64-linux-gnu
for f in /usr/lib/x86_64-linux-gnu/libKF6*.so.* /usr/lib/x86_64-linux-gnu/libKirigami*.so.*; do
    [ -e "$L/$(basename "$f")" ] || ln -s "$f" "$L/"
done
mkdir -p "$L/libexec/kf6" "$L/qt6/metatypes"
for f in /usr/lib/x86_64-linux-gnu/libexec/kf6/*; do [ -e "$L/libexec/kf6/$(basename "$f")" ] || ln -s "$f" "$L/libexec/kf6/"; done
for f in /usr/lib/x86_64-linux-gnu/qt6/metatypes/*; do [ -e "$L/qt6/metatypes/$(basename "$f")" ] || ln -s "$f" "$L/qt6/metatypes/"; done

export PATH=$PWD/hosttools/usr/bin:$PATH LD_LIBRARY_PATH=$PWD/hosttools/usr/lib/x86_64-linux-gnu
nice cmake -S bigscreen-ui -B build -DCMAKE_BUILD_TYPE=RelWithDebInfo \
    -DCMAKE_INSTALL_PREFIX=$HOME/src/bigscreen-suite/bsui-prefix -DCMAKE_PREFIX_PATH=$PWD/sysroot/usr \
    -DKDE_INSTALL_USE_QT_SYS_PATHS=OFF -DCMAKE_SKIP_INSTALL_RPATH=ON -DBUILD_TESTING=OFF
nice cmake --build build -j4
nice cmake --install build
```

What was missing on neon, in the order the configure step complained: the `KF6KirigamiPlatform` library the Kirigami CMake file names; `msgfmt` and `msgmerge`; `libexec/kf6/kconf_update`; `qt6kf6configcore_metatypes.json`. With those in place the build and install succeeded and the import proof in the audit passed. This is a workaround for a machine without root, not a path the suite recommends: it depends on the archive still offering the development packages of the installed versions.

## Qt ABI

- The plugin runs on the Qt it was built with and on later Qt 6 releases, never on an earlier one. A system package or a build on the television satisfies this by construction; a build must be redone only if Qt is downgraded.
- The library's C++ uses public Qt API only. Its ahead-of-time compiled QML refers to private Qt symbols, which carry no compatibility promise across Qt versions: two when built for Qt 6.11 (`QQmlPrivate::AOTCompiledContext::mark`), three when built for Qt 6.12.0 (those and `QQmlPrivate::AOTLookupValidation::validateLookupSignature`), measured with `nm`. The 6.12 build also needs one symbol versioned `Qt_6.12`, so it cannot load on Qt 6.11.
- **Rule: rebuild the module whenever Qt changes** (a private build and a `/usr` build alike; a distribution package is rebuilt by the distribution). One data point says the rule is cautious rather than always necessary: the plugin built for Qt 6.11.1 loaded under Qt 6.12.0 without a rebuild and passed its 5 tests (run 2). That is one pair of versions, forwards only, and it was not determined whether Qt ran the compiled code or fell back to the QML source embedded in the plugin. It is not a promise. `doctor` can tell when a rebuild is due, because the build records its Qt (below).
- Mixing two Qt builds in one process fails (measured in the Couchside evaluation: a module built for the system's Qt does not load under a PyPI PySide6 wheel). This is why Couchside is not in the first phases.
- A private build writes `BUILD-INFO` beside its `qmldir` (`commit=`, `qt=`, `kf=`, `arch=`), the convention Glance and Ambient already use, so `doctor` can say "built for Qt 6.11, this television has Qt 6.12: rebuild".

## Architectures

x86_64 was built and run (run 1). ARM64 was not: nothing in the library is architecture-specific (no assembly, no architecture conditions in its CMake files) and Alpine and Fedora build it for aarch64, but the suite has no ARM64 result of its own. Path 3's directory contains the architecture triplet, so one home directory cannot mix them. **Unverified on ARM64** until a Raspberry Pi run is recorded in the tracker.

## Headless services stay headless

The services that must run without a display are Python daemons: `bigscreen-bridge.service`, `bigscreen-remote.service`, the Assist service, the suite's updater. The rule for every adopted screen:

- The screen is a separate process from the service, started from a launcher tile. This is already so for Remote Settings (`qml6 Main.qml`) and Bridge Status (`qml6 main.qml`).
- No service unit, `Requires=`, start-up path, self-test or Python import refers to the module, to Kirigami or to Qt Quick.
- No service installer fails, or skips the service, because the module is missing. It warns.
- CI keeps a job that installs and starts each service in a container without Qt Quick, Kirigami or the module, and it must stay green.

Glance, Ambient and Assist's overlays are graphical programs already and are not affected, because their screens are not being migrated (plan, decision D2).

## When the module is missing or does not fit

The same behaviour for every adopted screen. Verified pieces are marked; the rest is the design implementers follow and test.

1. **The screen says so, on screen.** `Main.qml` (or `main.qml`) becomes a small file that imports only `QtQuick` and `QtQuick.Window`. It shows the window and loads the real interface from a second file with a `Loader`. If the `Loader`'s status becomes `Loader.Error`, for a missing module or one whose API no longer fits, the window shows a plain message instead: what is missing (`KDE Bigscreen UI, org.kde.bigscreen.ui`), that the service itself is running, and what to run (`bigscreen-suite doctor`). OK or Back closes it. Verified in run 1: a QML file importing the absent module fails with `module "org.kde.bigscreen.ui" is not installed`; that a `Loader` reports this as `Loader.Error` is standard Qt behaviour and is to be proven in the reference migration's tests.
2. **It says so in the journal.** The same sentence with the QML error text, once, through `console.error`.
3. **It never draws a half-working copy of the interface.** There is no second, upstream-free implementation of a screen. The message is the only fallback.
4. **Services stay up.** They are other processes (above). Remote keys, the bridge and Home Assistant keep working with the screen unavailable.
5. **Installers and `doctor` say so before anyone opens the screen** (above), with the commands.
6. **A self-test exists.** Each adopted screen can be loaded offscreen and exit 0 or 1 (`qml6 <SelfTest.qml>` under `QT_QPA_PLATFORM=offscreen`), following Assist's `--self-test`. Installers and `doctor` use it to tell "present" from "present and loads".

## Licence and redistribution

- The library is LGPL-2.0-or-later, with two QML files under `LGPL-2.1-only OR LGPL-3.0-only OR LicenseRef-KDE-Accepted-LGPL`. Importing it as a QML module at run time places no condition on the licence of a suite repository.
- Paths 1 to 3 do not redistribute it: the television gets it from its distribution or builds it from KDE's repository.
- Do not copy upstream QML or C++ into a suite repository. A copied file stays LGPL, has to keep its notices, and stops following upstream.
- An application that bundles the library in a Flatpak (Flimmer today) redistributes it: the bundle must carry the LGPL text and say where the exact source is (the repository and the commit). To be checked against Flimmer's bundle when it has a release; see [LICENSE_REVIEW.md](LICENSE_REVIEW.md) for the suite's open licence items.
- The example pictures (CC-BY-SA-4.0) are installed only with `BUILD_EXAMPLES=ON`, which none of the commands here use.

## Flimmer's reference

Flimmer (`Plasma-Bigscreen-Suite/filmmer`, a fork of `jclsn/flimmer`) already uses the library. Read at `origin/main` `56fec2c`:

| Aspect | What it does |
|---|---|
| Submodule | `bigscreen-ui` at `b5ad9c098a684b8bec23dd79a807532c4c49af2b` (18 October 2026, "gridview: Support inline header"), URL `https://invent.kde.org/devinlin/bigscreen-ui.git` |
| Against upstream | The URL is the library's old personal namespace. `git ls-remote` of it returns the same HEAD as the official address, so git still follows it; a plain web request is sent to a sign-in page. The commit is 34 commits behind the audited one and predates tag 0.1.0 |
| CMake | `USE_SYSTEM_BIGSCREEN_UI` (default ON): looks for `org/kde/bigscreen/ui/qmldir` under Qt's QML directory, `QML_IMPORT_PATH` and `QML2_IMPORT_PATH`, and stops with an explanatory error if absent. OFF: `add_subdirectory(bigscreen-ui)` with the module installed to `<libdir>/flimmer/qml`, and `main.cpp` adds that directory to the engine's import path relative to the executable |
| Arch package | `packaging/arch/bigscreen-ui/PKGBUILD` builds the same commit from the old URL as a separate `bigscreen-ui` package (`1.0.0.r56.gb5ad9c0`), for x86_64 and aarch64; Flimmer's package depends on it |
| Flatpak | `org.kde.Platform` 6.11 ("Bigscreen UI needs Qt 6.11"), built with `-DUSE_SYSTEM_BIGSCREEN_UI=OFF` from the submodule |
| Updates | Dependabot's `gitsubmodule` ecosystem, weekly; a comment asks for the PKGBUILD commit to be bumped by hand to match |
| Types it uses | `Label`, `ButtonDelegate`, `SwitchDelegate`, `ComboBoxDelegate`, `ProgressBar`, `PlaceholderMessage`, `Dialog`, `Toast`, `KeyNavigationGroup`, `BusyIndicator`, `TextField`, `NavigationBar`, `Button`, `Badge`, `Units` |

Consequences:

- A television with the suite's pinned module in `/usr` and a Flimmer built with `USE_SYSTEM_BIGSCREEN_UI=ON` would run Flimmer against a newer library than it was written for. Its Flatpak and its bundled builds are unaffected (they carry their own copy).
- Bringing Flimmer to the suite's pin is a change to a fork: its submodule URL and commit, the PKGBUILD, and a re-test of its interface. It belongs upstream first (`jclsn/flimmer`). Nothing is changed in this phase; it is decision D4 in the plan.

## Compatibility matrix

Only rows with a recorded run count as tested.

| System | Qt | KDE Frameworks | Plasma Bigscreen | Library | Source | Result |
|---|---|---|---|---|---|---|
| Test television before its update (10 December 2026), x86_64 | 6.11.1 | 6.31.0 | 6.8.2 | `ef7d939` | private prefix, development files unpacked by hand | Built; import proof and 5 Qt Quick Test results passed. Historical |
| **Test television after its update (10 December 2026), x86_64: the tested set** | **6.12.0** | **6.32.0** | 6.8.4 | `ef7d939` | system install in `/usr` (built on the box, installed by the owner) | Import proof without any import path; 14 of 14 pattern tests passed, offscreen |
| The same system | 6.12.0 | 6.32.0 | 6.8.4 | `ef7d939` | private prefix, system development packages, no root | Import proof; 5 of 5 and 14 of 14 passed, offscreen |
| The same system | 6.12.0 | 6.32.0 | 6.8.4 | `ef7d939` built for Qt 6.11.1 | the run 1 plugin, not rebuilt | Loaded; 5 of 5 passed. One observation, not a supported combination |
| KDE Flatpak runtime 6.11 with PySide BaseApp 6.11 | 6.11.3 | 6.32.0 | n/a | `ef7d939` | built in the Sdk | Loads (Couchside evaluation, before the update) |
| PyPI PySide6 wheel 6.11.1, 6.11.3, 6.12.1 with a module built for another Qt | wheel's | system's | n/a | `ef7d939` | | Fails by default (two Qt builds in one process); Couchside evaluation |
| ARM64 | | | | | | Not run |

## Not verified

- The system install in the live session with a real remote: every run was offscreen.
- A plugin built for a newer Qt on an older one (expected to fail: it needs a `Qt_6.12` symbol), and any other pair of Qt versions than 6.11.1 to 6.12.0.
- ARM64.
- The `doctor` finding, the launchers' import path handling and the on-screen message: designed here, built in the plan's steps 0 and 1.
