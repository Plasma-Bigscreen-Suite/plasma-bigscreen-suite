# Bigscreen UI adoption: dependency strategy

How the suite gets `org.kde.bigscreen.ui`, which revision, how screens find it, and what happens when it is missing. The library itself is described in [BIGSCREEN_UI_AUDIT.md](BIGSCREEN_UI_AUDIT.md); the work that depends on this is in [BIGSCREEN_UI_MIGRATION_PLAN.md](BIGSCREEN_UI_MIGRATION_PLAN.md). Earlier dependency notes for the suite are in [DEPENDENCY_REVIEW.md](DEPENDENCY_REVIEW.md).

## The pin

One revision for the whole suite:

| | |
|---|---|
| Repository | `https://github.com/KDE/bigscreen-ui.git`, KDE's GitHub mirror of the invent.kde.org repository |
| Commit | `ef7d939b8de6485ae2a64a7bce21182cd7991df6` |
| Version it reports | 0.1.0 (`kde-qmlmodule.version` in the installed module) |
| Minimum Qt | 6.11.0 |
| Minimum KDE Frameworks | 6.14.0 (Kirigami, KColorScheme, KConfig, KCoreAddons; KI18n for translations) |

The central record is `versions.toml`. Step 0 (plasma-bigscreen-suite #29, merged by the owner on 11 December 2026 (UTC) and released in v0.6.0) put it there as a new top-level table. The parser of earlier releases ignores that table (their `versions.load()` reads `schema`, `organization` and `repositories` only), so televisions with an older suite release keep reading the file. #29 checked that by running the previous `main`'s `versions.load()` on the new file. The table as #29 writes it, which differs from the flat `qt` and `kf` keys this document first proposed (found in suite #29); its `url` was invent.kde.org until that host began refusing GitHub's CI runners:

```toml
# Libraries some screens need at run time. Not repositories the suite installs a release of.
[libraries.bigscreen-ui]
url = "https://github.com/KDE/bigscreen-ui.git"
commit = "ef7d939b8de6485ae2a64a7bce21182cd7991df6"
version = "0.1.0"
minimum = { qt = "6.11.0", kf = "6.14.0" }
tested = { qt = "6.12.0", kf = "6.32.0", plasma_bigscreen = "6.8.4", architectures = ["x86_64"] }
```

`minimum` is the oldest Qt and KDE Frameworks the library builds and runs with; `tested` is the set the screens were last tested on. The reader validates the table strictly and accepts a file without it.

Moving the pin is a pull request to this repository that changes the commit, re-runs [BIGSCREEN_UI_TESTING.md](BIGSCREEN_UI_TESTING.md) for every adopted screen, and updates the tracker.

### One pin, and copies of it

This document first said "no repository carries a pin of its own". The reference migration showed where that cannot hold (found in remote #24): Remote's CI has to build the library, and the script that does it, `scripts/ci-ui-setup.sh`, names the commit. The rule is now:

- **`versions.toml` is the pin.** It is the only place where the commit is decided.
- **Nothing that runs on a television names a commit**: no screen, launcher or component installer. They find whatever module is installed; `doctor` compares it with the pin.
- **A repository that must build the library holds a copy of the commit**: the CI set-up script of a repository whose tests need the module (Remote's `scripts/ci-ui-setup.sh` in #24; Bridge's `bigscreen-status/tests/build-bigscreen-ui.sh`, run by the test image's `Dockerfile`, in #35), or the Flatpak manifest of an application that bundles it (Couchside's `flatpak/io.github.shreyasajj.Couchside.yml` in #43, which also has the commit as a constant in the unit test that guards the manifest). A copy must equal the pin and carries a comment that says where the pin is. Changing a copy alone is not allowed.
- **Keeping them in step is manual today.** None of #24, #29, #35 and #43 adds a check that compares a copy with `versions.toml` across repositories. The copies are listed in the tracker ("Copies of the pin"), and the pull request that moves the pin changes each of them in the same round, each with its own test run. An automated comparison, for instance in the suite's cross-repository tests, is proposed and not built.
- Flimmer's submodule is the one known place with a different commit, and is covered below.

An earlier version of this section asked for the wording of contracts section 13 and of the `versions.toml` comment to be changed before #29 merged. That was done: both, as merged, say that a CI script or a Flatpak manifest may hold a copy of the commit, which must equal the pin.

## Where the module comes from

In this order, on every television:

1. **The distribution's package**, when there is one. On 10 December 2026 Alpine, Fedora Rawhide, Void and openmamba package 0.1.0 and KDE neon carries it in its testing and unstable editions; the user edition, which the televisions run, does not: `apt-cache policy bigscreen-ui` finds nothing on the test television after its update to Qt 6.12.0.
2. **A build of the pinned commit installed for the whole system** by the television's owner, with root, where there is no package. This is the owner's chosen path and the state of the test television since 10 December 2026. Commands below.
3. **A build of the pinned commit in a private prefix**, without root, as the fallback where the owner cannot or does not want to install into `/usr`. Screens are pointed at it through `QML_IMPORT_PATH`. Commands below.

The suite's installer (`get.sh`, `bigscreen-suite install`) keeps its rule: it runs nothing as root and changes nothing of Plasma or the system. It does not build or install the library. It checks for it and prints what to do, the way it prints the steps for the `input` group today (`components.py`). Concretely:

- `bigscreen-suite doctor` gains findings about the library, for each installed component whose screen needs the module. Missing or unfitting is a WARNING naming the screens that will not open, with the exact commands. It is not a PROBLEM: every service keeps working.
- `bigscreen-suite install` prints the same findings at the end of an install. It never fails an install for them.
- Each component's own installer warns when its screen needs the module, as `bigscreen-remote`'s `install.sh` warns when `qml6` is missing.

As built in #29 (merged) and #24 (a draft, not merged), with the corrections to the design above:

- **Which screens.** A screen declares that it needs the library by its installed QML containing `import org.kde.bigscreen.ui`; there is no key in a component record, as the plan first said (found in suite #29). The suite reads `~/.local/share/bigscreen-remote/ui/` and `~/.local/share/bigscreen-bridge/releases/<release>/bigscreen-status/`. A release without the import gets no finding, and `qtpaths6` is not even asked. If a component moves its screen's files, the finding goes quiet: no false warning, but no warning either.
- **Where `doctor` looks.** The private prefix first, then Qt's QML directory (`qtpaths6 --query QT_INSTALL_QML`, else the first `<libdir>/qt6/qml`). It does not look at `QML_IMPORT_PATH` in its own environment (found in suite #29): a module reachable only through a variable exported in some shell is "not installed" to it. Remote's `install.sh` is different on this point: it also looks along `QML_IMPORT_PATH`.
- **What it reads.** `kde-qmlmodule.version`; the Qt the plugin was built for, as major.minor from the plugin's `.note.qt.metadata` ELF note, or as the full version from `BUILD-INFO` when the copy has one; the running Qt from where `libQt6Core.so.6` points; the KDE Frameworks libraries and Kirigami's `qmldir`.
- **The findings**, all WARNING, subject `bigscreen-ui`, each naming the screens and saying "The services are not affected.":
  - `<screens> will not open: KDE Bigscreen UI (org.kde.bigscreen.ui) is not installed (looked in ...)`, with the distribution-package advice and the build commands for the whole system and for the private prefix;
  - `<screens> may not open: KDE Bigscreen UI in <folder> (<where>) was built for Qt X but this television has Qt Y; its compiled QML uses Qt's private symbols, so it must be rebuilt when Qt changes`, with the rebuild commands for that copy;
  - `KDE Bigscreen UI in <folder> is version V, not the tested 0.1.0 (commit ef7d939); <screens> may not work as tested` (or the same for a commit read from `BUILD-INFO`);
  - `<screens> will not open: KDE Frameworks parts that KDE Bigscreen UI needs are missing`, with one `sudo apt install` line, or "needs KDE Frameworks 6.14.0 or newer";
  - `<screens> will not open: KDE Bigscreen UI needs Qt 6.11.0 or newer and this television has Qt X`.
- **A component's installer does not use those words.** Remote's `install.sh` prints its own short warning and points to `doctor` rather than repeating the commands: `Warning: KDE Bigscreen UI (org.kde.bigscreen.ui) is not installed, so the Remote Settings app will show only a message. The remote itself keeps working. To see what to install, run: bigscreen-suite doctor`. It never fails for it (found in remote #24). Bridge's `scripts/install-tv.sh` does the same with Bridge's names: `Warning: KDE Bigscreen UI (org.kde.bigscreen.ui) is not installed, so the Bridge Status screen will show only a message. The bridge itself keeps working. To see what to install, run: bigscreen-suite doctor` (bridge #35). "In the same words" in the design above, and in contracts section 13 of #29, is therefore not literally what was built; the two say the same thing at different lengths.
- **`uninstall`.** The private prefix lives inside the suite's data folder, which `uninstall` used to delete whole. #29 makes it keep the prefix and print how to remove it (found in suite #29).
- **Not reported**: a module without `kde-qmlmodule.version` (a distribution package may not ship one).

### Why not ship a built plugin

The module is a native plugin. A copy built by the suite would have to match the television's architecture and be no newer than its Qt, and its ahead-of-time compiled QML refers to private Qt symbols (below). The suite's services that ship binaries (Glance, Ambient, Assist) already carry that burden with a build-from-source fallback; adding a second such artefact for a library that distributions are starting to package is not worth it. A build on the television, or the distribution's package, always matches.

## Import path

| Where the module is | What a screen needs |
|---|---|
| Qt's own QML directory (paths 1 and 2) | Nothing. `qml6` and every Qt program find it |
| A private prefix (path 3) | `QML_IMPORT_PATH=<prefix>/lib/<triplet>/qml` in the screen's environment, or `qml6 -I <that directory>` |

The private prefix has one fixed place so that launchers, `doctor` and tests agree: `${XDG_DATA_HOME:-$HOME/.local/share}/bigscreen-suite/bigscreen-ui` (its QML directory is `lib/<triplet>/qml` under it; `<triplet>` is `x86_64-linux-gnu` or `aarch64-linux-gnu` on Debian-family systems). Launchers add it to `QML_IMPORT_PATH` only when that directory exists; a television with the system module needs no environment at all. Launchers that change: `bigscreen-remote`'s settings tile and `settings_app.py`, `bigscreen-bridge`'s `bigscreen-status/run.sh`.

That place is inside the suite's own data folder. `bigscreen-suite uninstall` deleted that folder whole, and so would have deleted the owner's build with it; #29 changes `uninstall` to keep the prefix (found in suite #29).

As built in Remote (found in remote #24): the launcher accepts `<prefix>/lib*/*/qml` and `<prefix>/lib*/qml`, takes the first that holds `org/kde/bigscreen/ui/qmldir`, and puts it first on `QML_IMPORT_PATH`, leaving any existing value after it; with no such directory the environment is untouched. For Bridge Status, as built in bridge #35 (a draft): the screen is started with `systemd-run --user`, which does not pass the caller's environment to the unit, so `run.sh` gives the unit the path with `--setenv=QML_IMPORT_PATH=...` when the private build holds the module's `qmldir` (`lib*/*/qml`, then `lib*/qml`), ahead of any existing value; without a private build it sets nothing. Both cases are tested.

When both exist, the private prefix wins (Qt searches `QML_IMPORT_PATH` first). That is deliberate: it is the pinned commit.

## Building the pinned commit

### Packages needed (KDE neon and Ubuntu names)

`cmake` (3.30 or newer), `g++`, `git`, `gettext`, `kf6-extra-cmake-modules`, `qt6-base-dev`, `qt6-declarative-dev`, `kf6-kirigami-dev`, `kf6-ki18n-dev`, `kf6-kcolorscheme-dev`, `kf6-kcoreaddons-dev` (`kf6-kconfig-dev` comes with KColorScheme's). At run time, by the KDE neon package names that #29's `doctor` prints (found in suite #29): `kf6-kcolorscheme`, `kf6-kconfig`, `kf6-kcoreaddons`, `kf6-ki18n` and `kf6-kirigami`. The plugin links KColorScheme and KConfigCore directly; `doctor` also looks for the KCoreAddons and KI18n libraries and for Kirigami's `qmldir`. Plasma Bigscreen already installs all of them. An earlier version of this paragraph named `qml6-module-org-kde-kirigami` for Kirigami; #29 prints `kf6-kirigami` for KDE neon. On Fedora, as used by Remote's CI: `extra-cmake-modules`, `qt6-qtbase-devel`, `qt6-qtdeclarative-devel`, `kf6-kirigami-devel`, `kf6-ki18n-devel`, `kf6-kcolorscheme-devel`, `kf6-kcoreaddons-devel`, `kf6-kconfig-devel`.

### Path 2: for the whole system (needs root for the last step)

```sh
sudo apt install cmake g++ git gettext kf6-extra-cmake-modules qt6-base-dev qt6-declarative-dev \
    kf6-kirigami-dev kf6-ki18n-dev kf6-kcolorscheme-dev kf6-kcoreaddons-dev
git clone https://github.com/KDE/bigscreen-ui.git
git -C bigscreen-ui checkout ef7d939b8de6485ae2a64a7bce21182cd7991df6
cmake -S bigscreen-ui -B bigscreen-ui/build -DCMAKE_BUILD_TYPE=RelWithDebInfo \
    -DCMAKE_INSTALL_PREFIX=/usr -DKDE_INSTALL_USE_QT_SYS_PATHS=ON -DBUILD_TESTING=OFF
cmake --build bigscreen-ui/build -j4
sudo cmake --install bigscreen-ui/build
```

Keep `bigscreen-ui/build/install_manifest.txt`: these files belong to no package. Before installing a distribution package of the library later, remove them (`sudo xargs rm -f < install_manifest.txt`), or the package manager will report a conflict.

These commands write no `BUILD-INFO`, and neither do the ones #29's `doctor` prints for a system install. `doctor` then knows such a copy only by the major.minor in the plugin's ELF note: it will warn after an update from Qt 6.12 to 6.13, and not after one from 6.12.0 to 6.12.1.

Status: **installed on the test television, 10 December 2026**, against Qt 6.12.0 and KDE Frameworks 6.32.0. The development packages were installed by the owner; the build was made without root in `~/src/bigscreen-suite/bsui-system-build` (`-DCMAKE_INSTALL_PREFIX=/usr -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF`; with the distribution's ECM, `/usr` as prefix puts the module in Qt's own QML directory without the explicit option), staged with `DESTDIR` and checked offscreen, then installed by the owner with `sudo cmake --install`. 77 files: the module in `/usr/lib/x86_64-linux-gnu/qt6/qml/org/kde/bigscreen/ui` and translations in `/usr/share/locale`; none of those paths existed before. `qml6` now finds the module with no environment, and the audit's 14 pattern tests pass against it. That build directory holds the `install_manifest.txt` and must be kept.

### Path 3: private prefix, no root, development packages installed

```sh
prefix=${XDG_DATA_HOME:-$HOME/.local/share}/bigscreen-suite/bigscreen-ui
cmake -S bigscreen-ui -B bigscreen-ui/build -DCMAKE_BUILD_TYPE=RelWithDebInfo \
    -DCMAKE_INSTALL_PREFIX="$prefix" -DKDE_INSTALL_USE_QT_SYS_PATHS=OFF \
    -DCMAKE_SKIP_INSTALL_RPATH=ON -DBUILD_TESTING=OFF
cmake --build bigscreen-ui/build -j4
cmake --install bigscreen-ui/build
printf 'commit=ef7d939b8de6485ae2a64a7bce21182cd7991df6\nqt=%s\n' "$(qtpaths6 --query QT_VERSION)" \
    > "$prefix/lib/$(gcc -dumpmachine)/qml/org/kde/bigscreen/ui/BUILD-INFO"
```

The last command is required, not optional (found in suite #29). It records the commit and the full Qt version beside the module's `qmldir`. Without it `doctor` knows only the major.minor from the plugin's ELF note, and a patch update of Qt cannot be seen. The commands `doctor` prints for the private prefix include it.

Status: **run on the test television, 10 December 2026**, against Qt 6.12.0 and KDE Frameworks 6.32.0, into the shared test prefix `~/src/bigscreen-suite/bsui-prefix` (76 files, 72 MB with debug information; configure 2 s, build 1 min 18 s at `-j4`). The import proof and the 14 pattern tests pass against it. It is the fallback and the copy implementers may point `QML_IMPORT_PATH` at; it wins over the system install when set. That run was made before the `BUILD-INFO` line existed; whether the shared test prefix has the file was not checked for this revision.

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

- **The rule, as implemented in #29: a copy is right for the Qt it was built with, and any difference is a warning to rebuild** (found in suite #29). This document used to say two things at once: here, that the plugin "runs on the Qt it was built with and on later Qt 6 releases" and "must be redone only if Qt is downgraded"; and below, "rebuild whenever Qt changes". The first was a guess from Qt's general compatibility promise, which does not cover the private symbols in the next point, and it is withdrawn. A build for a newer Qt on an older one is known to fail (below); a build for an older Qt on a newer one loaded once and is not relied on.
- The library's C++ uses public Qt API only. Its ahead-of-time compiled QML refers to private Qt symbols, which carry no compatibility promise across Qt versions: two when built for Qt 6.11 (`QQmlPrivate::AOTCompiledContext::mark`), three when built for Qt 6.12.0 (those and `QQmlPrivate::AOTLookupValidation::validateLookupSignature`), measured with `nm`. The 6.12 build also needs one symbol versioned `Qt_6.12`, so it cannot load on Qt 6.11.
- **Rule: rebuild the module whenever Qt changes** (a private build and a `/usr` build alike; a distribution package is rebuilt by the distribution). One data point says the rule is cautious rather than always necessary: the plugin built for Qt 6.11.1 loaded under Qt 6.12.0 without a rebuild and passed its 5 tests (run 2). That is one pair of versions, forwards only, and it was not determined whether Qt ran the compiled code or fell back to the QML source embedded in the plugin. It is not a promise. `doctor` can tell when a rebuild is due: to major.minor from the plugin itself, and exactly when the build recorded its Qt in `BUILD-INFO` (below).
- Mixing two Qt builds in one process fails (measured in the Couchside evaluation: a module built for the system's Qt does not load under a PyPI PySide6 wheel). This is why Couchside is not in the first phases.
- A private build writes `BUILD-INFO` beside its `qmldir`, the convention Glance and Ambient already use, so `doctor` can say "built for Qt 6.12.0 but this television has Qt 6.12.1: rebuild". As built in #29 the file has two keys, `commit=` and `qt=`; the `kf=` and `arch=` this document first listed are not written or read (found in suite #29).

## Architectures

x86_64 was built and run (run 1). ARM64 was not: nothing in the library is architecture-specific (no assembly, no architecture conditions in its CMake files) and Alpine and Fedora build it for aarch64, but the suite has no ARM64 result of its own. Path 3's directory contains the architecture triplet, so one home directory cannot mix them. **Unverified on ARM64** until a Raspberry Pi run is recorded in the tracker.

## Headless services stay headless

The services that must run without a display are Python daemons: `bigscreen-bridge.service`, `bigscreen-remote.service`, the Assist service, the suite's updater. The rule for every adopted screen:

- The screen is a separate process from the service, started from a launcher tile. This is already so for Remote Settings (`qml6 Main.qml`) and Bridge Status (`qml6 main.qml`).
- No service unit, `Requires=`, start-up path, self-test or Python import refers to the module, to Kirigami or to Qt Quick.
- No service installer fails, or skips the service, because the module is missing. It warns.
- CI keeps a job that installs and starts each service in a container without Qt Quick, Kirigami or the module, and it must stay green. In Remote (#24) that is the unchanged `ci` job, with a unit test (`tests/unit/test_package.py`) asserting that the service names no Qt Quick, Kirigami, PySide or Bigscreen UI module.
- The job that tests a screen is a different job in a different container. Ubuntu 24.04 has Qt 6.4 and cannot run an adopted screen's tests; Remote's `ui` job runs in `fedora:45`, pinned by digest, with the library built at the pin by `scripts/ci-ui-setup.sh` (found in remote #24). Bridge Status's key tests run in an image built on the suite's television image (KDE neon, Qt 6.12), which builds the library at the pin with `bigscreen-status/tests/build-bigscreen-ui.sh` (bridge #35). Couchside's wheel-based tests load `Shell.qml`, which imports neither Kirigami nor the library; the tests that need the library run inside the built Flatpak (couchside #43).

Glance, Ambient and Assist's overlays are graphical programs already and are not affected, because their screens are not being migrated (plan, decision D2).

## When the module is missing or does not fit

The same behaviour for every adopted screen. Verified pieces are marked; the rest is the design implementers follow and test.

1. **The screen says so, on screen.** `Main.qml` (or `main.qml`) becomes a small file that imports only `QtQuick` and `QtQuick.Window`. It shows the window and loads the real interface from a second file with a `Loader`. If the `Loader`'s status becomes `Loader.Error`, for a missing module or one whose API no longer fits, the window shows a plain message instead: what is missing (`KDE Bigscreen UI, org.kde.bigscreen.ui`), that the service itself is running, and what to run (`bigscreen-suite doctor`). OK or Back closes it. Verified in run 1: a QML file importing the absent module fails with `module "org.kde.bigscreen.ui" is not installed`. Proven in the reference migration's tests (remote #24, `tests/qml-missing`, 9 results): with the library hidden by a shadow `qmldir`, the message page is shown and focused, the pages are not loaded, one `console.error` line names the module and `bigscreen-suite doctor`, and Return, Enter, Select, Escape and Back close the window while Down does not. The wording Remote uses: title "Remote Settings cannot open"; text "It needs KDE Bigscreen UI (org.kde.bigscreen.ui), which is not installed or does not fit this version of Qt. The remote itself keeps working. To see what to install, run this in a terminal on this computer: bigscreen-suite doctor".
   **A limit found in remote #24:** the message page covers only what the loaded file imports. Remote's `Main.qml` keeps `Backend`, which imports `org.kde.plasma.workspace.dbus`; if that module is missing the window fails entirely, as it did before the migration, and no message is shown. Each adopted screen has to say which imports stay in its entry file.
   **Corrections found in bridge #35 and couchside #43.** (a) "Imports only `QtQuick` and `QtQuick.Window`" does not hold for Bridge Status: its `main.qml` stays a `QQC2.ApplicationWindow` that imports Qt Quick Controls and Kirigami, because the window's background, palette and font come from it and the look must not change. With either of those missing the whole window fails, as before; with the library missing, too old or built for another Qt the message page is shown. Contracts section 13, merged with #29, still states the stricter rule and has to be amended or #35 changed before #35 merges. (b) A `Loader` cannot be used when the loaded part is itself a window: since Qt 6.7 a `Window` created by a `Loader` in a window-less item is never shown. Couchside's entry file creates its window with `Qt.createComponent` and `createObject`. (c) A file that uses the library only through an attached type (`BigscreenUI.BackHandler.onActivated`) compiles without error against a library that lacks the type, so a `Loader` reports no error and Back silently does nothing. Bridge's entry file therefore also compiles `components/Card.qml`, which uses a type directly, before loading the page. (d) Couchside is not covered by the suite's `doctor`, so its message page gives its own repair command (`flatpak update --user io.github.shreyasajj.Couchside`) instead of naming `doctor`.
2. **It says so in the journal.** The same sentence with the QML error text, once, through `console.error`.
3. **It never draws a half-working copy of the interface.** There is no second, upstream-free implementation of a screen. The message is the only fallback.
4. **Services stay up.** They are other processes (above). Remote keys, the bridge and Home Assistant keep working with the screen unavailable.
5. **Installers and `doctor` say so before anyone opens the screen** (above), with the commands.
6. **A self-test exists.** Each adopted screen can be loaded offscreen and exit 0 or 1, following Assist's `--self-test`. As built in Remote: `qml6 ui/Main.qml -- --self-test` exits 0 when the pages load and 1 when they do not (tested both ways, on the television and in CI). The design said installers and `doctor` would use it to tell "present" from "present and loads"; neither does. #29's `doctor` only reads files and Remote's `install.sh` only looks for the `qmldir`. The self-test is used by the tests and is there for a person to run. Bridge Status has the same switch in #35 (`--self-test`: 0 with the library, 1 without).

## Licence and redistribution

- The library is LGPL-2.0-or-later, with two QML files under `LGPL-2.1-only OR LGPL-3.0-only OR LicenseRef-KDE-Accepted-LGPL`. Importing it as a QML module at run time places no condition on the licence of a suite repository.
- Paths 1 to 3 do not redistribute it: the television gets it from its distribution or builds it from KDE's repository.
- Do not copy upstream QML or C++ into a suite repository. A copied file stays LGPL, has to keep its notices, and stops following upstream.
- An application that bundles the library in a Flatpak (Flimmer today; Couchside with #43, a draft) redistributes it: the bundle must carry the LGPL text and say where the exact source is (the repository and the commit). To be checked against Flimmer's bundle when it has a release; see [LICENSE_REVIEW.md](LICENSE_REVIEW.md) for the suite's open licence items. Couchside's manifest in #43 names the repository and the commit, installs all of the library's licence texts under `/app/share/licenses/io.github.shreyasajj.Couchside/bigscreen-ui/`, and has an integration test that checks they are there.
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
| KDE Flatpak runtime 6.11 with PySide BaseApp 6.11 | 6.11.3 | 6.32.0 | n/a | `ef7d939` | built in the Sdk | Loads (Couchside evaluation, before the update). Couchside's Back tests with the real library: 30 of 30 passed there, and the same file passes inside the Flatpak built in CI (couchside #43, head `0be4af3`) |
| Bridge Status's test image (KDE neon, the suite's television image), x86_64 | 6.12 | not recorded | n/a | `ef7d939` | built in the image by `bigscreen-status/tests/build-bigscreen-ui.sh` | Bridge Status's key tests pass in CI's integration level (bridge #35, head `01b267d`) |
| PyPI PySide6 wheel 6.11.1, 6.11.3, 6.12.1 with a module built for another Qt | wheel's | system's | n/a | `ef7d939` | | Fails by default (two Qt builds in one process); Couchside evaluation |
| CI container `fedora:45` (Remote's `ui` job), x86_64 | 6.11.2 | 6.30 | n/a | `ef7d939` | built in the job by `scripts/ci-ui-setup.sh`, installed in the container's `/usr` | Remote Settings' tests: 48 and 9 Qt Quick Test results and 7 integration results passed, offscreen (remote #24, as reported for `df07c0b`). The oldest Qt any suite screen has been tested on |
| The test television, x86_64 | 6.12.0 | 6.32.0 | 6.8.4 | `ef7d939` | system install, and again the private prefix | Remote Settings' tests: the same counts against the system install; against the private prefix, 46 and 9 at the earlier commit `f0d7059` (remote #24). Bridge Status's tests: 44, 4 and 6 results passed, offscreen (bridge #35). `doctor` from #29 run read-only against the real `/usr`: finds the system install, "built for 6.12", no problems |
| `ubuntu:24.04` container | 6.4 | | n/a | | | Cannot be used: Qt is older than the library's minimum (remote #24) |
| ARM64 | | | | | | Not run |

## Not verified

- The system install in the live session with a real remote: every run was offscreen.
- A plugin built for a newer Qt on an older one (expected to fail: it needs a `Qt_6.12` symbol), and any other pair of Qt versions than 6.11.1 to 6.12.0.
- ARM64.
- The `doctor` findings are built, tested and merged (#29). Remote's and Bridge's launcher and installer handling and the on-screen messages are built and tested in drafts that are not merged (#24, #35). Still not verified about them: the Qt-mismatch finding on a real Qt upgrade (it was tested with fixtures); a distribution that packages the library; anything on the television's display.
- **A known limit, not a gap in testing:** `doctor` cannot detect a patch-level Qt update for a copy without `BUILD-INFO`, and the system install in the television's `/usr` has none.
- Couchside's bundled copy on the television: nothing was installed there during the work on #43.
- That every copy of the pin equals `versions.toml`: checked by reading, on 11 December 2026, for Remote's CI script (#24), Bridge's test-image script (#35) and Couchside's manifest and its test constant (#43). No test compares them across repositories.
