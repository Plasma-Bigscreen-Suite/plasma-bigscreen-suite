# Installing the suite on a television

## Everything, with one line

On the television, as its desktop user (not root, no sudo), in a terminal:

```sh
curl -fsSL https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/releases/latest/download/get.sh | sh
```

That installs the core set, Bigscreen Bridge, Bigscreen Remote, Plasma Glance, Plasma Ambient and
Plasma Assist, and the suite's own command `bigscreen-suite`. It needs `curl`, `sha256sum` and
Python 3.12 or newer as `python3`, which Plasma Bigscreen on KDE neon 24.04 has. Nothing asks a
question, so it also works over ssh. Everything the organization has for the television, the
applications too (they need `flatpak`):

```sh
curl -fsSL https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/releases/latest/download/get.sh | sh -s -- --all
```

What it does, in order (it prints each step before it does it):

1. `get.sh` (the copy attached to the suite's latest release) downloads the suite's command,
   `bigscreen-suite-<version>.pyz`, and the release's `SHA256SUMS`, and checks the one against
   the other. On a mismatch it stops and nothing is installed. The whole script is one function
   called on its last line, so a download that stops halfway runs nothing.
2. The checked command installs itself in `~/.local/share/bigscreen-suite/releases/<version>/`,
   runs its own health check, points `~/.local/share/bigscreen-suite/current` at it and links
   `~/.local/bin/bigscreen-suite` to it.
3. For each component it takes the release named in [versions.toml](../versions.toml), the
   tested set: the releases the cross-repository tests last passed against together. It downloads
   that release's own installer (`get.sh`, for the bridge `install.sh`), checks it against the
   SHA-256 recorded in versions.toml and against the release's `SHA256SUMS`, and only then runs
   it. That installer does the rest exactly as when you run it yourself: it checks its own
   downloads, installs under `~/.local/share/<component>`, and starts the component's user
   service. One component failing does not stop the others; the summary says which.
   Bigscreen Remote is checked for what it needs from root first (below).
4. Each chosen application is installed its own project's way, for this user only (below).
5. It writes `bigscreen-suite-update.timer` and its service to `~/.config/systemd/user/` and
   turns the timer on (see [updates.md](updates.md)).
6. It says what to do next: open Remote Settings, Glance Settings, Ambient Settings and Assist Settings from the
   application list; in Home Assistant, add the Bigscreen Bridge integration through HACS and
   type the pairing code Bridge Status shows; run `plasma-assist setup`.

Downloads use HTTPS with the system's certificate checks, never anything weaker: `curl` gets
`--proto =https`, and the suite's command refuses any address or redirect that is not https://.

### Options

Options go after `sh -s --`; the same can be given as variables, for example in a script:

| Option | Variable | Effect |
| --- | --- | --- |
| `--apps stremio-tv,couchside` | `BIGSCREEN_SUITE_APPS=stremio-tv,couchside` | these applications as well, of `stremio-tv`, `couchside`, `vacuumtube`, `flimmer` |
| `--all` | `BIGSCREEN_SUITE_ALL=1` | every application as well |
| `--only bridge,glance` | `BIGSCREEN_SUITE_ONLY=bridge,glance` | exactly these and nothing else, of `bridge`, `remote`, `glance`, `ambient`, `assist` and the applications |
| `--no-auto-update` | `BIGSCREEN_SUITE_NO_AUTO_UPDATE=1` | every automatic update off: each component's, the suite's, and the suite's updates of applications |
| | `BIGSCREEN_SUITE_ENFORCE=1` | refuse what this system cannot run instead of only saying so (see [Other systems](#other-systems)) |
| | `BIGSCREEN_SUITE_SERVICE_BACKEND=xdg-supervisor` | what runs the services, instead of what the suite finds (see [Without systemd](#without-systemd)); remembered, `auto` takes it back. An installation is moved to another only when this is set |
| | `BIGSCREEN_SUITE_VERSION=v1.2.3` | that release of the suite (and so its tested set) instead of the latest |

Exactly what is chosen:

- no option: the core set (`bridge`, `remote`, `glance`, `ambient`, `assist`), no application;
- `--only a,b`: exactly the named components and applications, nothing else;
- `--apps a,b`: the named applications in addition to the core set, or in addition to what
  `--only` names; it takes applications only;
- `--all`: every application in addition to the core set, or to what `--only` names.

Names are the short names above or the repository names (`plasma-glance`, `VacuumTube`); an
unknown name stops with exit status 2 before anything is installed. An option wins over its
variable.

```sh
curl -fsSL https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/releases/latest/download/get.sh | sh -s -- --only glance,assist
curl -fsSL https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/releases/latest/download/get.sh | sh -s -- --apps stremio-tv,couchside
```

### Running it again

Running the line again is safe and is the way to repair or complete an install. The suite's
command is replaced only by a newer or equal release; a component that is already at its tested
release or newer is left as it is ("already installed; left as it is"), because its own updater
keeps it current and the suite never installs an older release over a newer one. A component
that is missing, or one whose install failed or was cut off, is installed or gets its service. One that is
installed and whose service has failed is reported as `failed`, with exit status 1. A service you switched
off yourself stays off. Automatic updates that were switched off
stay off ([updates.md](updates.md#turning-updates-off-and-on-again)).

### What each one is, and what the suite does or only prints

| | Installed from | The suite does | The suite only prints (root) |
| --- | --- | --- | --- |
| bridge, glance, ambient, assist | the tested release's own `install.sh`/`get.sh`, checked against versions.toml and `SHA256SUMS` | downloads, checks, runs it | |
| remote | the tested release's own `get.sh`, checked the same way, once a release carries one (see below) | checks the `input` group and `/dev/uinput`, then downloads, checks, runs it | `sudo usermod -aG input <you>`; the uinput udev rule and `udevadm` reload |
| stremio-tv | the release's Flatpak bundle for this machine, checked against the SHA-256 pinned in versions.toml (its releases up to 0.8.1 have no `SHA256SUMS`) | adds Flathub for this user (signature checks on), `flatpak install --user --bundle` | |
| couchside | its signed Flatpak repository: the `.flatpakref` on GitHub Pages, whose signing key must match the SHA-256 pinned in versions.toml | only on x86_64, the one processor it is built for: adds Flathub, `flatpak install --user --from` the checked `.flatpakref`; Flatpak checks every download against that key | |
| vacuumtube | Flathub's VacuumTube for the whole system, and the release's own `install.sh` and `vacuumtube-bridge-update`, checked against `SHA256SUMS` and versions.toml | runs `install.sh` (per user), starts the updater once so it builds now | `sudo flatpak remote-add --system --if-not-exists flathub ...`, `sudo flatpak install --system -y flathub rocks.shy.VacuumTube` |
| flimmer | upstream [jclsn/flimmer](https://github.com/jclsn/flimmer)'s release bundle, checked against the SHA-256 pinned in versions.toml (upstream publishes no checksums) | nothing yet: upstream has published no release, so nothing is pinned; it says so | |
| ha-bigscreen-bridge | HACS in Home Assistant | | the HACS steps and the address, at the end |

Root steps are never run by the suite. A component or application that waits for them is
reported as `needs root steps`, Flimmer as `not available`; neither counts as a failure (exit
status 0). Run the printed commands, then the same line again.

**Bigscreen Remote.** It needs your user in the `input` group and a writable `/dev/uinput`
(volume and waking the television also need `cec-client`, from the `cec-utils` package). Once
those root steps are done the suite installs it with its release's `get.sh`, which releases carry
from 0.6.0 on together with the install files and `SHA256SUMS`. A version set that pins an older
release has no installer the suite can check: `install` then names its README's line and installs
nothing.

**VacuumTube.** The Bigscreen Bridge build is made from Flathub's VacuumTube, which must be
installed for the whole system first: that needs root, so it is printed. The release's updater
then builds it for this user. Release v100.0.0 is made for VacuumTube 2.1.2; while Flathub ships
another version (2.1.1 when this was written), the updater refuses to build, records that, and
Flathub's VacuumTube runs unchanged. `status` and `doctor` say so, and the updater tries again
every day: once Flathub ships 2.1.2, the build happens by itself.

**Flimmer.** The suite installs upstream Flimmer, not the organization's fork. Upstream has no
release yet, so `--apps flimmer` explains that and does nothing; upstream's README's other way is
building it yourself with `flatpak-builder --user`. Bigscreen Bridge cannot control Flimmer: that
needs code that is only on the organization's fork and that upstream has not merged; `status`
says so.

**The Home Assistant integration** runs in Home Assistant, not on the television: HACS, Custom
repositories, `https://github.com/Plasma-Bigscreen-Suite/ha-bigscreen-bridge`, type Integration.
The bridge does not report the integration's version; `status` shows how many clients it has
paired, and which paired last.

## One component, with one line

Each component has its own line, which installs its latest release, checked against that
release's `SHA256SUMS`, without the suite:

```sh
curl -fsSL https://github.com/Plasma-Bigscreen-Suite/plasma-glance/releases/latest/download/get.sh | sh
curl -fsSL https://github.com/Plasma-Bigscreen-Suite/plasma-ambient/releases/latest/download/get.sh | sh
curl -fsSL https://github.com/Plasma-Bigscreen-Suite/plasma-assist/releases/latest/download/get.sh | sh
curl -fsSL https://github.com/Plasma-Bigscreen-Suite/bigscreen-bridge/releases/latest/download/install.sh | sh
curl -fsSL https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote/releases/latest/download/get.sh | sh
```

Each takes `sh -s -- --no-auto-update`. The suite's `status`, `update`, `doctor` and `uninstall`
work for components installed this way too: they read what each component wrote for itself.

## The command

```sh
bigscreen-suite status            # versions, services, update timers, last updates, staged releases
bigscreen-suite status --json
bigscreen-suite update            # ask each component's own updater, and the suite's, to run now
bigscreen-suite doctor            # look for known problems; each comes with its fix
bigscreen-suite doctor --json     # the same as data, with what every component can do here
bigscreen-suite doctor --verbose  # begins with what this system is
bigscreen-suite probe             # everything the suite can tell about this system (--json, --only)
bigscreen-suite install [--only a,b] [--apps a,b] [--all] [--no-auto-update]
bigscreen-suite update [--only a,b]
bigscreen-suite uninstall [--only a,b]
```

`status` reads each component's own records (its `current` link, its `update-state.json` or
`state/update.json`, its unit states) and asks `flatpak --user info` about the applications;
the suite keeps no copy of them.

`doctor` looks for the problems televisions have had: an update timer that is missing, or off
(reported, not changed: it may be off on purpose); a service that failed, is switched off, or is missing
because an installation did not end; a settings folder or
credentials file that other users can read, or that belongs to root after an installer was run
with sudo; programs built for a newer Qt than the television has (the component's installer then
builds it from source, which needs development packages), or Assist's overlay missing for the
same reason (Assist then has to be removed and installed again); the bridge not seeing a component that runs, or a bridge too old to know the
components; Bigscreen Remote without the `input` group or a writable `/dev/uinput` (with the
commands), or without `cec-client`; Couchside still pointing at its repository's old address (with
the `flatpak remote-modify` that fixes it); VacuumTube without Flathub's system-wide application,
refused for another VacuumTube version, not built yet, or with its timer off; an application
behind its tested release; a settings screen that imports KDE Bigscreen UI on a television without
a copy that fits (below); a component that needs something this system does not have, and a feature
that is lost for the same reason (`limitation`, with what still works). It only reads; exit status 1
when it found a problem.

If an uninstaller fails, the suite keeps its command and records so you can retry
with the same command after correcting the failure. Other selected uninstallers still run.

`uninstall` removes the applications the suite installed (`flatpak uninstall --user`;
VacuumTube's release `install.sh --remove`, which leaves Flathub's system-wide VacuumTube), runs
each component's own uninstaller (`install.sh --uninstall` inside the installed release,
Bigscreen Remote's `uninstall.sh` in its data folder) and then removes the suite's command, timer
and folder (a private build of KDE Bigscreen UI in that folder is kept: it is yours, see below).
With `--only` it removes exactly those and keeps the suite. The bridge has no
uninstaller; the suite prints the commands that remove it. Settings in `~/.config` and the
applications' data in `~/.var/app` are kept.

Exit status: 0 done; 1 something failed (the output says what); 2 a usage error, or run as root;
3 a download did not match its checksum; 75 another `bigscreen-suite` command was running.

## Other systems

The suite asks what a system has, not what it is called: which C library, where Qt is, whether the
session is Bigscreen's, what starts services. A distribution it has never heard of is used like any
other when everything a component needs is there. `bigscreen-suite probe` prints the facts, each with
where it came from; [contracts.md](contracts.md), sections 15 to 17, says what is made of them.

Every component gets its own answer: usable, usable with limitations (it says what is lost and what
still works), or not usable (it says what is missing and how to get it). One that cannot run changes
nothing for the others.

**For now this is advice.** Everything is installed and updated as before, and the answers are
printed. With `BIGSCREEN_SUITE_ENFORCE=1` (or `true`, `yes`, `on`; anything else is off) a component that cannot run is left out of the default set
(`not supported here`), and fails, before anything is downloaded, when you named it with `--only` or
`--apps`.

What is missing is named in the words of this system's package manager (apt, dnf, apk, pacman,
zypper, xbps, portage, nix, rpm-ostree, bootc and transactional-update), with `sudo` or `doas`. On
any other system you get the list of what is missing with each project's address. The commands are
only printed.

**Programs that do not fit.** Before a component's installer runs, the suite reads the compiled
programs of its release and compares them with this system: processor, C library, every library and
version they need. None of them is run for that. When none fits, it says why and has the component
built here from the release's source, or names the tools that are missing for it.

### Without systemd

The suite uses what the system has to run services for you: systemd as always, dinit's or runit's
user services, or a supervisor of its own that your Plasma session starts at login
(`~/.config/autostart/bigscreen-suite-services.desktop`). Nightly updates run there too. Nothing needs
root, and `bigscreen-suite status --json` names the one in use as `service_backend`.

**The components have to know of it.** Their releases so far only bring systemd units, so on such a
system the suite installs its own command and tells you which components cannot run yet. A component's
release that supports it needs nothing more from you.

```sh
bigscreen-suite service status plasma-glance.service      # also start, stop, restart, enable, disable
bigscreen-suite service auto-update plasma-glance-update.timer off
tail -n 50 ~/.local/share/bigscreen-suite/state/log/plasma-glance.log
```

An installation stays with what runs its services, also when `install` is run where that cannot be
seen (a container that shares your home folder, `su`, cron, ssh): it then stops with a message and
changes nothing. After really changing the system's service manager run

```sh
BIGSCREEN_SUITE_SERVICE_BACKEND=auto bigscreen-suite install
```

once: it moves every installed component over and keeps your settings, pairings and which updates are
off. `doctor` reminds you.

## KDE Bigscreen UI

Some settings screens are being moved to KDE's Bigscreen UI library (`org.kde.bigscreen.ui`, from
<https://invent.kde.org/libraries/bigscreen-ui>). A screen that uses it needs it at run time; no
service does. The suite never builds, downloads or installs it, never runs anything as root for it
and never changes Plasma: `bigscreen-suite doctor` and `install` look for it and print the
commands below.

**Which revision.** One for the whole suite, recorded in [versions.toml](../versions.toml) as
`[libraries.bigscreen-ui]`: commit `ef7d939b8de6485ae2a64a7bce21182cd7991df6` (version 0.1.0).
It is fetched from KDE's GitHub mirror of the invent.kde.org repository.
It needs Qt 6.11.0 and KDE Frameworks 6.14.0 or newer; the tested set is below. Never upstream's
latest commit: a newer one is adopted by a pull request here that moves the pin and re-runs the
screens' tests. `versions.toml` is the pin; nothing that runs on a television names a commit. A
component's CI script or a Flatpak manifest may hold a copy of it, which must equal the pin.

**Which screens.** Only a release whose screen imports the module needs it: Remote Settings and
Bridge Status, from the releases that adopt it on. The suite reads the installed screen's QML
(`~/.local/share/bigscreen-remote/ui`, `~/.local/share/bigscreen-bridge/releases/<release>/bigscreen-status`)
for `import org.kde.bigscreen.ui`; nothing is said for a release that does not import it, or for
Glance, Ambient, Assist and the applications (Flimmer's Flatpak carries its own copy).

**Where it comes from**, in this order:

1. The distribution's `bigscreen-ui` package, where there is one (Fedora 44 and newer, Alpine, Void
   and openmamba package 0.1.0; KDE neon's user edition, which the televisions run, does not):
   `sudo dnf install bigscreen-ui` on Fedora. `doctor` and `install` print that line there, and the
   build below only where no package is known.
2. A build of the pinned commit installed for the whole system by the television's owner (root):

   ```sh
   sudo apt install cmake g++ git gettext kf6-extra-cmake-modules qt6-base-dev qt6-declarative-dev \
       kf6-kirigami-dev kf6-ki18n-dev kf6-kcolorscheme-dev kf6-kcoreaddons-dev
   git clone https://github.com/KDE/bigscreen-ui.git bigscreen-ui
   git -C bigscreen-ui checkout ef7d939b8de6485ae2a64a7bce21182cd7991df6
   cmake -S bigscreen-ui -B bigscreen-ui/build -DCMAKE_BUILD_TYPE=RelWithDebInfo -DBUILD_TESTING=OFF \
       -DCMAKE_INSTALL_PREFIX=/usr -DKDE_INSTALL_USE_QT_SYS_PATHS=ON
   cmake --build bigscreen-ui/build -j4 && sudo cmake --install bigscreen-ui/build
   ```

   Keep `bigscreen-ui/build/install_manifest.txt`: those files belong to no package. Before
   installing a distribution package later, remove them (`sudo xargs rm -f < install_manifest.txt`).
3. Without root (the development packages above must be there), a private prefix for this user,
   `${XDG_DATA_HOME:-~/.local/share}/bigscreen-suite/bigscreen-ui`:

   ```sh
   prefix=${XDG_DATA_HOME:-$HOME/.local/share}/bigscreen-suite/bigscreen-ui
   cmake -S bigscreen-ui -B bigscreen-ui/build -DCMAKE_BUILD_TYPE=RelWithDebInfo -DBUILD_TESTING=OFF \
       -DCMAKE_INSTALL_PREFIX="$prefix" -DKDE_INSTALL_USE_QT_SYS_PATHS=OFF -DCMAKE_SKIP_INSTALL_RPATH=ON
   cmake --build bigscreen-ui/build -j4 && cmake --install bigscreen-ui/build
   printf 'commit=ef7d939b8de6485ae2a64a7bce21182cd7991df6\nqt=%s\n' "$(qtpaths6 --query QT_VERSION)" \
       > "$prefix/lib/$(gcc -dumpmachine)/qml/org/kde/bigscreen/ui/BUILD-INFO"
   ```

   On a system without Debian's `lib/<triplet>` folders the module goes to `lib64/qml` or `lib/qml`:
   `bigscreen-suite doctor` prints these commands with the right folder and package names.

   The launchers of adopted screens put `<prefix>/lib/<triplet>/qml`, `<prefix>/lib64/qml` or
   `<prefix>/lib/qml` on `QML_IMPORT_PATH` when it exists, so it wins over a copy in `/usr`. `BUILD-INFO` records the commit and the exact Qt it
   was built with; `uninstall` keeps the prefix.

   Without `BUILD-INFO` (a plain `/usr` install or a distribution package has none) only the Qt
   major and minor version the plugin was built for are known, read from the plugin itself: a
   change from Qt 6.12 to 6.13 is detected, a patch-level update such as 6.12.0 to 6.12.1 is not.

**What `doctor` says**, as warnings (never problems), naming the screens that will not open, each
with the commands: the module is in neither place; the copy a screen loads was built for another
Qt than the one the television runs (its compiled QML uses Qt's private symbols, so it must be
rebuilt whenever Qt changes: read from the plugin's own metadata, major and minor version, or the
whole version from `BUILD-INFO`); it is another version or commit than the pin; the KDE Frameworks
parts it needs (KColorScheme, KConfig, KCoreAddons, KI18n, Kirigami) are missing or older than
6.14; Qt is older than 6.11. `install` prints the same after its summary. Neither ever fails or
skips a component for it: every service, the remote keys, the bridge and Home Assistant keep
working, and the screen itself shows a message saying what is missing.

**Tested set** (only rows with a recorded run count):

| System | Qt | KDE Frameworks | Plasma Bigscreen | Library | Source | Result |
| --- | --- | --- | --- | --- | --- | --- |
| KDE neon 24.04 user edition, x86_64 (the test television, 10 December 2026) | 6.12.0 | 6.32.0 | 6.8.4 | `ef7d939` | built on the television, installed in `/usr` by its owner | loads with no import path; the upstream pattern tests pass, offscreen |
| the same | 6.12.0 | 6.32.0 | 6.8.4 | `ef7d939` | private prefix, no root | loads through `QML_IMPORT_PATH`; the same tests pass, offscreen |
| ARM64 hardware (Raspberry Pi) | | | | | | not run |
| Fedora 45, aarch64, virtual machine (1 January 2027) | 6.12.1 | 6.33.0 | 6.8.4 | 0.1.0 | Fedora's `bigscreen-ui` package | Bridge Status opens in the Bigscreen session; the pattern tests were not run |

## Flatpak

A Flatpak is the usual "one click" install on Plasma. The applications are Flatpaks already and
are installed as such (above). For the components it was assessed for each part and is not
built; none of them fits it without losing what it is for.

| Part | What it needs on the television | Under Flatpak |
| --- | --- | --- |
| Bigscreen Bridge | session D-Bus name `org.bigscreen.Bridge`; KWin scripting to see windows; MPRIS of every player; system volume and display power; a listening WebSocket port for Home Assistant; `systemd --user` units and its nightly updater | Owning a well-known name and talking to KWin, every MPRIS player and the display needs `--talk-name`/`--own-name` holes wide enough to defeat the sandbox. A Flatpak cannot install a user unit, so it would not start with the session; Flatpak would update it instead of its own updater, which never updates during playback. Not worth it. |
| Plasma Glance | layer-shell overlays above other apps; session D-Bus name; logind on the system bus for wake-up; its user service | Layer-shell works through Wayland, but starting with the session again needs a unit the Flatpak cannot install (`--autostart` portal only starts it after login, not as a service with restart). Possible later with real effort, losing the deferred-update logic to Flatpak's own updates. |
| Plasma Ambient | the idle protocol (`ext-idle-notify`), layer-shell, session D-Bus name, its user service | Same as Glance; idle detection inside the sandbox works through Wayland. Possible later with the same loss. |
| Plasma Assist | the microphone (PipeWire), a Python environment with its wake-word model, layer-shell overlay, credentials file, its user service | The microphone works through the portal and `--socket=pipewire`; Python and the model fit in a runtime. Starting as a service and the always-listening wake word without a visible window are what the portal model does not offer. |
| `bigscreen-suite` | writes user units, runs other installers, reads other components' files | The opposite of a sandbox; not a candidate. |

Worth doing later, if any: **Assist's settings window** alone (a normal windowed Qt app that
reads and writes `~/.config/plasma-assist` through a filesystem hole and talks to
`org.bigscreen.Assist`) would be a reasonable Flatpak, but it is installed together with the
assistant already, so it would add a second install path without a gain. For the services, the
one-line installers above are the install path.
