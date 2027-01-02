# How the television stays up to date

Glance, Ambient, Assist, Remote and the suite's own command each update themselves, and so does
the bridge. Each component has its own updater, its own user timer and its own on/off setting;
the suite never replaces them. All of them work the same way:

1. find the latest release through `https://github.com/Plasma-Bigscreen-Suite/<repo>/releases/latest`;
2. stop if it is not newer than the installed release, or if it failed here before (an older
   release is never installed);
3. download it and check it against the release's `SHA256SUMS`;
4. stage it beside the running release, switch to it only when nothing is in use, check that the
   new version answers, and switch back to the previous release when it does not (that release
   is then never tried again).

From the first install on, components follow their own latest releases. `versions.toml` (the
tested set) decides only what a fresh install starts from; `bigscreen-suite status` shows each
installed release next to its tested one.

## When each one runs

| | Nightly (a missed night runs when the television is next on) | Session start | On wake from suspend | When idle again, while a release waits | By hand |
| --- | --- | --- | --- | --- | --- |
| Plasma Glance | 04:40 + up to 30 min, `plasma-glance-update.timer` | 2 min after (plus the same random delay) | yes, from logind `PrepareForSleep(false)` | yes, at most every 10 min | Update now in Glance Settings, `plasma-glance update` |
| Plasma Ambient | 04:50 + up to 30 min, `plasma-ambient-update.timer` | 2 min after | yes, while a release waits | yes, at most every 10 min | Update now in Ambient Settings (Advanced), `plasma-ambient update` |
| Plasma Assist | 04:40 + up to 30 min, `plasma-assist-update.timer` | 2 min after | yes | yes, at most every 10 min | Update now in Assist Settings (Updates and reset) |
| `bigscreen-suite` | 05:20 + up to 30 min, `bigscreen-suite-update.timer` | 2 min after | a night missed while asleep runs on wake | not needed: it has nothing on screen | `bigscreen-suite update` |
| Bigscreen Bridge | 03:00 + up to 1 h, `bigscreen-bridge-update.timer` | no | no | no (it never switches during playback) | `bigscreen-bridge update`. `systemctl --user start bigscreen-bridge-update.service` only installs while its automatic updates are on; otherwise it just looks |
| Bigscreen Remote | 04:30 + up to 30 min, `bigscreen-remote-update.timer` | no | a night missed while asleep runs on wake | no (it waits while Remote Settings is open) | `bigscreen-remote update` |

What "in use" means: Glance waits while it shows something; Ambient while it shows pictures that
were asked for (pictures it shows by itself because the television is idle do not hold it back);
Assist while it listens or answers; the bridge while something plays. The details are in each
component's README.

`bigscreen-suite update` starts every installed component's own updater
(`systemctl --user start --no-block <component>-update.service`) and the suite's, and returns;
`bigscreen-suite status` shows what each did.

## The applications

| | How it stays current | By hand |
| --- | --- | --- |
| Stremio TV | Its bundle has no update address of its own, so the suite updates it: each night `bigscreen-suite maintain` moves it to the release in the suite's tested set, checked against the SHA-256 pinned there, when that is newer. A new Stremio TV release reaches the television when the daily `versions` workflow pins it, that pull request is merged, the suite releases and updates itself (the next night then installs it). Stremio TV's own optional updater (`native/packaging/auto-update`) is not installed by the suite: for a release without `SHA256SUMS` (all up to 0.8.1) it installs the bundle unchecked. | `bigscreen-suite update --only stremio-tv` |
| Couchside | Itself: Settings, Updates installs a new version from its signed repository (Flatpak checks it against the repository's key); `flatpak update` does too. The suite does nothing. | Settings, Updates; `flatpak update --user io.github.shreyasajj.Couchside` |
| VacuumTube | Flathub updates VacuumTube itself (system-wide, with the system's Flatpak updates). Its own `vacuumtube-bridge-update.timer` (04:45 + up to 30 min) rebuilds the Bigscreen Bridge build when its repository has a new release or Flathub updated VacuumTube; it refuses, and changes nothing, while Flathub's version is not the one that release is for. | `bigscreen-suite update --only vacuumtube`, or `vacuumtube-bridge-update` |
| Flimmer | Like Stremio TV, by the suite to the pinned release, once upstream has one. | `bigscreen-suite update --only flimmer` |
| Home Assistant integration | HACS, in Home Assistant. | HACS |

With `--no-auto-update` at install the suite's nightly run does not update applications until its timer
is switched on, and VacuumTube's timer is turned off.

## What the suite's own update does

`bigscreen-suite-update.service` runs `bigscreen-suite maintain`, which:

1. updates the suite's command: the new `bigscreen-suite-<version>.pyz` is checked against its
   release's `SHA256SUMS`, staged in `releases/<version>.new/`, and run (`health`: it loads every
   part and the tested set and must answer with its version). Only then does `current` move to
   it, in one rename, and the health check runs again through `current`; when that fails,
   `current` goes back to the previous release. A release that failed is listed under `bad` in
   `~/.local/share/bigscreen-suite/state/update.json` and skipped from then on. The previous
   release is kept for the switch back; older ones are removed. When another `bigscreen-suite`
   command is running it waits (exit 75) and systemd tries again 10 minutes later.
2. looks at every installed component's update timer and logs what it found in the journal and in
   `~/.local/share/bigscreen-suite/state/timers.json`:
   - turned off by the person: left off. For Glance, Ambient and Assist the settings switch (and
     `--no-auto-update`) turns the timer's unit file off, so a disabled timer is their setting
     "off". For the bridge the setting is `update.auto` in `~/.config/bigscreen-bridge/config.json`;
   - the bridge's setting is on but its timer is disabled: somebody disabled the timer, so it is left
     off, and `doctor` says so;
   - off because switching it on failed or was not reached at install, which `install.json` records:
     switched on now, the suite's own timer too;
   - enabled but not running (after a unit file was replaced, for example): started;
   - missing: reported with the component's install line, which puts it back. The suite does not
     write a component's units itself.
3. moves Stremio TV (and Flimmer, once pinned) to their tested releases, unless automatic updates
   were turned off at install. The tested set it uses is the one inside the running command, so
   pins that arrive with a new release of the suite are installed the night after it updated.

## Turning updates off, and on again

| | Off | On |
| --- | --- | --- |
| All, at install | `... get.sh \| sh -s -- --no-auto-update` | |
| Plasma Glance | Nightly update switch in Glance Settings, or `systemctl --user disable --now plasma-glance-update.timer` | the switch, or `systemctl --user enable --now plasma-glance-update.timer` |
| Plasma Ambient | Ambient Settings, Advanced, or `systemctl --user disable --now plasma-ambient-update.timer` | the switch, or `... enable --now plasma-ambient-update.timer` |
| Plasma Assist | Automatic updates switch in Assist Settings, or `systemctl --user disable --now plasma-assist-update.timer` | the switch, or `... enable --now plasma-assist-update.timer` |
| Bigscreen Bridge | `"update": {"auto": false}` in its config.json, or its installer with `--no-auto-update` | `"auto": true`, then `systemctl --user enable --now bigscreen-bridge-update.timer` |
| Bigscreen Remote | `systemctl --user disable --now bigscreen-remote-update.timer`, or its installer with `--no-auto-update` | `... enable --now bigscreen-remote-update.timer` |
| VacuumTube's bridge build | `systemctl --user disable --now vacuumtube-bridge-update.timer` | `... enable --now vacuumtube-bridge-update.timer` |
| `bigscreen-suite` | `systemctl --user disable --now bigscreen-suite-update.timer` | `systemctl --user enable --now bigscreen-suite-update.timer` |

`--no-auto-update` also switches off what is installed already and up to date. With `--only` or `--apps`
it holds for what you name and for the suite, and `install` lists what else still updates itself.

**Once off, they stay off.** Running the install line again without `--no-auto-update`, or having the
suite install a newer release over an older one, does not turn on what was switched off, however that
was done; `install` names what is off, with the command that switches it on. A component that was not
there before starts with its updates on, unless the option is given.

Without systemd, the same timers are run by the suite ([install.md](install.md#without-systemd)):
`bigscreen-suite service auto-update <name>-update.timer on|off` in place of the `systemctl` lines.

With a component's timer off, none of its automatic runs happen (not at night, not at session
start, not on wake, not when idle); its Update now still works. Turning the suite's timer off
stops only the suite's own update and its look at the timers; the components keep updating.

## Seeing what happened

```sh
bigscreen-suite status
journalctl --user -u plasma-glance-update.service -n 50     # or any other <name>-update.service
```

Each component's settings window shows its last update too. The records `status` reads:
`~/.local/share/plasma-glance/update-state.json`, `~/.local/share/plasma-ambient/update-state.json`,
`~/.local/share/plasma-assist/state/update.json`, `~/.local/share/bigscreen-bridge/update-state.json`
(only a release that failed), `~/.local/state/vacuumtube-bridge/installed` and `refused`, and
`~/.local/share/bigscreen-suite/state/update.json`. Bigscreen Remote writes no record; its log is
`journalctl --user -u bigscreen-remote-update.service`.

## Compatibility checks

Independent component updates can temporarily produce mixed releases. The cross workflow checks
these bounded combinations whenever refs propose newer core components: the current tested set,
the full proposed set, each changed component advanced alone, and each changed component left at
its tested release while the others advance. Duplicate sets are removed: one changed component
runs two sets; all five changed components run at most twelve. The sets after the first two use at
most four concurrent runners, and a failing set does not stop the others.

The daily tested-set workflow invokes this matrix before proposing pins. Its proposal depends on
all combinations passing; ordinary CI repeats the current tested set. A manual CI dispatch can
supply refs to test selected release tags or branches. The plan looks up the commit of every
distinct ref once, and every set checks out those commits, so a branch or tag that moves during a
run changes nothing. Each job logs the commits and the seconds each component took to build
(also in its `files-cross-<set>-integration` artifact) and uses a separate test/coverage artifact
ID. Inputs are strictly parsed as repository=ref in Python,
never executed as shell commands. None of these jobs installs into a real television or session.

The jobs build and run the pinned sources in a Fedora 45 container, pinned by digest, that the
suite prepares itself (`tests/cross/support/setup-fedora.sh`), with Python 3.12 like the
television. They never run the setup scripts of the component releases: those need the KDE neon
archive, and an outage there must not stop pull requests, releases or proposals. Lint checks that
nothing but the `KDE neon (live)` workflow uses neon's servers (`forbid-hosts` in `ci.yml`). That
workflow runs the same tests on the tested set with the live neon packages, the television's own,
once a day; nothing waits for it, and it says whether the archive or the tests failed.

Glance and Ambient are compiled once per revision. The tested set runs first, then the proposed
set; together they hold every revision of the plan, and they hand the built programs to the sets
after them. Runs on main also keep them in a cache for later runs, when every ref is a release.
A program is used again only for the same component commit, container image, architecture, C
library, toolchain and Qt packages, compiler variables, work folder and build recipe, and only
when its SHA-256 is right; anything else is built, so a run without a cache gives the same result.
The Python components are installed in every job. Test results are never kept.

This covers the real Bridge, Remote, Glance, Ambient and Assist peers on isolated buses. It does
not claim every possible subset, Home Assistant version or independently updated Flatpak runtime
is tested. Applications in versions.toml remain installation pins, not cross-tested media players.
A failure blocks the tested-set proposal; it does not stop an already-installed component's own
updater. No installed configuration or updater policy changes in this work.
