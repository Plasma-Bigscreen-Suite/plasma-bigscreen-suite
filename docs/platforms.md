# Which systems the suite works on

There is no list of supported distributions. The suite looks at what a system has and works out,
for each component, whether it can run there. A distribution or a custom build that nobody has
tried needs no entry anywhere: if what a component needs is there, it is used like any other.

This page says how that is decided, how to ask your own system, and what has been tested so far.
The tables below are a record of tests. Nothing in the suite reads them.

Moving a television from KDE neon to another system: [migrating.md](migrating.md).

## How it is decided

1. **The probe collects facts.** It reports the processor, the C library, Qt, KDE Frameworks,
   whether Plasma Bigscreen is installed and running, what starts services, sound, remote input,
   CEC, Python, Flatpak and more. Each fact says where it came from and how sure it is. The probe
   only reads: it needs no root and no network, and writes nothing.
2. **Each component states what it needs** in terms of those facts
   ([requirements.json](../src/bigscreen_suite/data/requirements.json)). A requirement may not
   refer to a distribution or a package manager; the suite refuses a declaration that does.
3. **Each component gets its own answer**: `ok`, `limited` (it works without some feature, and it
   says which), `blocked` (something it must have is missing, and it says how to get it) or
   `unknown`. One component's answer never changes another's.

The distribution's name and package manager are used for one thing: wording the install commands
the suite prints for you.

**The answers are advice for now.** Components are installed and updated whatever the answer is.
Set `BIGSCREEN_SUITE_ENFORCE` to `1`, `true`, `yes` or `on` to have the suite refuse what cannot
run. Any other value, or none, leaves it off. The full rules are in
[contracts.md](contracts.md), sections 15 to 17.

The probe checks for what it knows to look for, so a component can be `ok` and still fail. What a
test turns up is added, as the Python 3.15 problem under [Fedora](#fedora-kde-45) was.

## Ask your own system

Run these as the television's desktop user, not as root. They need suite 0.9.0 or newer.

With the suite installed:

```sh
bigscreen-suite probe                          # every fact, one per line
bigscreen-suite probe --only qt,libc,init      # only some sections
bigscreen-suite probe --json > probe.json      # with the source and certainty of each fact
bigscreen-suite doctor --verbose               # known problems, after a summary of the system
bigscreen-suite doctor --json > doctor.json    # the answer for every component, installed or not
```

`probe` exits with 0 whatever it finds. `doctor` exits with 1 when it found a problem.

Without installing anything, download the two programs from the latest release, check them and run
them from where they are:

```sh
mkdir -p ~/suite-check && cd ~/suite-check
base=https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/releases/latest/download
curl -fsSLO "$base/SHA256SUMS"
program=$(grep -o 'bigscreen-suite-[0-9.]*\.pyz' SHA256SUMS)
curl -fsSLO "$base/bigscreen_probe.py"
curl -fsSLO "$base/$program"
grep -e ' bigscreen_probe\.py$' -e ' bigscreen-suite-.*\.pyz$' SHA256SUMS | sha256sum -c -

python3 bigscreen_probe.py                     # the facts; Python 3.9 or newer
python3 "$program" doctor --json               # the answers; Python 3.12 or newer
```

`sha256sum` must say `OK` for both files. Before anything is installed, use `doctor --json`: plain
`doctor` looks for problems with installed components, so it prints `No problems found.` In the
JSON, look under `components` at `state`, `unmet`, `limited` and `root_steps`. Run it inside the
Plasma Bigscreen session or over ssh while that session is running. Otherwise the session's D-Bus
may not answer, and components are reported as blocked for that reason alone.

## What has been tested

As of 31 December 2026.

| Status | Meaning |
| --- | --- |
| verified | everything the component does was run on that system and passed |
| partial | some of it was run and passed; the gap column says what was not |
| blocked | it cannot work there at the moment, for the reason given |
| failed | it was run and did not work |
| untested | nobody has run it there; no claim either way |

Nothing is `verified` yet. A container has no real login, screen, sound, remote or CEC adapter, so
a container test alone never counts as more than `partial`.

A fresh install starts from the releases in [versions.toml](../versions.toml), which can be older
than the versions below; each component then updates itself.

| Component | KDE neon 24.04 | Fedora KDE 45 | Nura v26.12 | aarch64 |
| --- | --- | --- | --- | --- |
| `bigscreen-suite` command | partial | partial | untested | untested |
| Bigscreen Bridge | partial | blocked | untested | untested |
| Bigscreen Remote | partial | blocked | untested | untested |
| Plasma Glance | partial | partial | untested | untested |
| Plasma Ambient | partial | partial | untested | untested |
| Plasma Assist | partial | blocked | untested | untested |
| Stremio TV | partial | untested | untested | untested |
| Couchside, VacuumTube | untested | untested | untested | untested |
| Flimmer | blocked | blocked | blocked | blocked |

Flimmer is blocked everywhere because upstream has published no release to install. The Home
Assistant integration runs in Home Assistant, not on the television, so it is not listed.

### KDE neon 24.04

A real television PC: x86_64, glibc 2.39, Python 3.12.3, Qt 6.12.0, KDE Frameworks 6.33.0, Plasma
Bigscreen 6.8.4, systemd. Results from 8 December are from the same television with Plasma 6.8.2;
[HARDWARE_VALIDATION.md](../HARDWARE_VALIDATION.md) has the details.

| Component | Status | Versions tested | Method | Gap |
| --- | --- | --- | --- | --- |
| `bigscreen-suite` command | partial | probe 1.0.0, before its release in 0.9.0 | The probe ran on the television without errors. CI runs the installer in an Ubuntu 24.04 container with the same glibc and Python | The suite's own installer, `doctor` and nightly update have not run on the television; its components were installed one by one |
| Bigscreen Bridge | partial | not recorded | On the television on 8 December: running, health check answered, paused and resumed a real player | Current release not retested; encrypted connection to Home Assistant not checked |
| Bigscreen Remote | partial | not recorded | On the television on 8 December: receiver and CEC adapter open, television put in standby and woken once | Current release not retested; unplugging devices and PC suspend not tested |
| Plasma Glance | partial | 0.6.6; 0.5.5 on screen | The released 0.6.6 program loads its views on the television, offscreen, in an isolated session. 0.5.5 showed overlays in the live session on 8 December | 0.6.6 has not been shown on the real screen |
| Plasma Ambient | partial | 0.7.7; 0.6.2 running | The same offscreen check for 0.7.7. 0.6.2 was running and answering on 8 December | 0.7.7 has not been shown on the real screen |
| Plasma Assist | partial | 0.9.9; 0.8.3 running | The same offscreen check for the 0.9.9 overlay. 0.8.3 was running on 8 December, and its microphone test opened and closed | The 0.9.9 overlay has not been shown on the real screen; no complete voice request recorded |
| Stremio TV | partial | 0.10.2 | On 8 December its FFmpeg decoded H.264 and HEVC test clips on the graphics card, and the bridge paused and resumed it | Current release, picture on screen and HDR not checked |
| Couchside, VacuumTube | untested | | | No recorded test |

KDE neon's package archive was unreachable on 30 and 31 December, so there are no results against
its live packages for those days.

### Fedora KDE 45

glibc 2.44, Python 3.15.3, Qt 6.12.1, KDE Frameworks 6.33.0, Plasma Bigscreen 6.8.4, systemd.
**Tested in x86_64 containers only.** Nobody has run the suite in a real Bigscreen session on
Fedora.

| Component | Status | Versions tested | Method | Gap |
| --- | --- | --- | --- | --- |
| `bigscreen-suite` command | partial | the change released as 0.9.0 | [Container](https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/actions/runs/52821017352): the probe, the installer with stand-in components, every package name it prints | Real login, services and nightly update |
| Bigscreen Bridge | blocked | 0.13.0 | Passes the [cross-repository tests](https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/actions/runs/52849855997) in a Fedora container, but only with Python 3.12 added | Python 3.15, see below |
| Bigscreen Remote | blocked | 0.11.0 | The same | The same |
| Plasma Glance | partial | 0.6.6 source | [Container](https://github.com/Plasma-Bigscreen-Suite/plasma-glance/actions/runs/52875664819): its installer builds it from source, the program loads, and its tests pass, with windows on a virtual KWin screen | Real session, screen, cameras, hardware decoding |
| Plasma Ambient | partial | 0.7.7 source | [Container](https://github.com/Plasma-Bigscreen-Suite/plasma-ambient/actions/runs/52876709984): the prebuilt program and a source build both install and start, and starting when idle works on a virtual KWin screen | Real session and screen |
| Plasma Assist | blocked | 0.9.9 source | [Container](https://github.com/Plasma-Bigscreen-Suite/plasma-assist/actions/runs/52869371301): the overlay's tests pass, with the service on Python 3.12 | Python 3.15, see below |
| Stremio TV, Couchside, VacuumTube | untested | | | Everything |

Two things to know before trying it:

- **Bridge, Remote and Assist do not work with Fedora's own Python yet.** All three use the library
  `dbus-next` 0.2.3, which
  [cannot be imported on Python 3.15](https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/actions/runs/52811239906).
  It needs `typing.no_type_check_decorator`, which Python 3.15 removed. The probe looks for exactly
  that, and `doctor --json` reports the three as `blocked` with the code `python.no-dbus-next`, on
  any system whose `python3` lacks it (after suite 0.10.0; that release and older ones do not name it).

  **Recommended: wait** for component releases that no longer need the library. A fix for the bridge
  is in progress. The finding ends when an installed release says itself that it does not need the
  library, or with the suite's next release that knows it.

  **Untested workaround: an older Python beside Fedora's.** Nobody has run the real components or
  their nightly updates this way; a container test covers only that the library loads. It also
  **changes `python3` for everything this user runs**, not only for the suite.

  1. `sudo dnf install python3.14`
  2. Link it: `ln -s /usr/bin/python3.14 ~/.local/bin/python3`. `~/.local/bin` must come first in
     `PATH` for the whole login, because the nightly updates look for `python3` too.
  3. Install the three. Uninstall Remote and Assist first if they are there (their settings stay),
     since they keep the Python environment they have.

  To undo it, remove the link: `rm ~/.local/bin/python3`. What was installed through the link stops
  working then and has to be installed again.
- **Glance has to be built on the television.** Its prebuilt program needs a private part of Qt
  under the name `Qt_6_PRIVATE_API`; Fedora's Qt calls it `Qt_6.12_PRIVATE_API`. The installer
  notices that the program does not start and builds from source, for which you need the
  [packages listed in the migration guide](migrating.md#fedora-kde-45).

### Nura v26.12

Nura is the new name of postmarketOS. It is based on Alpine 3.25: musl 1.2.6 instead of glibc,
`apk`, systemd 262, Python 3.14. For a PC the device is `generic-x86_64`.

**Everything is untested.** There is no ready-made Nura image with Plasma Bigscreen and no Nura
container to test in; you build the image yourself. What to expect from what is known:

| Component | Status | What is known |
| --- | --- | --- |
| Bigscreen Bridge | untested | `dbus-next` does load on Python 3.14 |
| Bigscreen Remote | untested | Needs a C compiler and headers, as everywhere, for its `evdev` library |
| Plasma Glance, Plasma Ambient | untested | The released programs are built for glibc and cannot run on musl; they have to be built from source on the television |
| Plasma Assist | untested | The same for the overlay. The wake word and live captions are not available: their libraries are not published for musl |
| Applications | untested | Need Flatpak; whether a Nura image includes it was not checked |

The nearest test is an Alpine 3.25 container with Plasma Bigscreen 6.8.4 and Qt 6.12.1. There, the
probe, the suite's installer with stand-in components and the whole test suite
[pass](https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/actions/runs/52821017352).
That covers musl and Alpine's basic tools. It is not Nura, has no systemd, and ran none of the
real components.

### aarch64 (64-bit ARM)

Untested. Glance, Ambient and Assist's overlay have no prebuilt aarch64 programs and must be built
from source. Stremio TV publishes an aarch64 Flatpak.

### Systems without systemd

**No released component runs without systemd yet.** Their releases bring systemd user units only. The
suite's side is there: it can run services and nightly updates in other ways, and picks one from what
the system has. A component can use it once its release brings a description of its services
(`services.json`, [contracts.md](contracts.md), section 19). Until then the suite installs its own
command there and says which components it cannot start.

| What runs the services | Status | Method | Gap |
| --- | --- | --- | --- |
| runit, a `runsvdir` of your own | partial | [Container](https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/actions/runs/53021297675) with Void Linux and its runit | Real components, login and screen |
| dinit user services | partial | The same with Chimera Linux and its dinit | The same |
| The suite's own supervisor, started by the desktop's autostart | partial | The same in Alpine 3.25, Fedora 45 and Ubuntu 24.04 | The same; in Ubuntu it was named by hand, because that image has no Plasma |

Each container ran a whole life with stand-in components whose services really run: install, log out
and in, a nightly update, an upgrade, one that fails and is undone, and uninstall. A file and a
command stood in for the login.

What to expect in use is in [install.md](install.md#without-systemd).

### Everything else

Untested, whichever distribution it is. That says nothing about whether it works. Ask the
[probe and doctor](#ask-your-own-system), then read [migrating.md](migrating.md) for a careful way
to try it.

## Repeat or add a result

The container results come from [platforms.yml](../.github/workflows/platforms.yml), which tests the
systems of [matrix.json](../tests/platforms/matrix.json) in turn and keeps each probe report as an
artifact. To report a result from a real system, open an issue with:

- the output of `bigscreen-suite probe --json` and `bigscreen-suite doctor --json`. Read both
  first: they contain your user name and paths, though no passwords or tokens;
- the version of each component, from `bigscreen-suite status`;
- which steps of the [checklist](migrating.md#5-check-everything) passed, failed or were skipped.
