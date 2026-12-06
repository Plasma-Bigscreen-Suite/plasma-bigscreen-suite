# Installing the suite on a television

## Everything, with one line

On the television, as its desktop user (not root, no sudo), in a terminal:

```sh
curl -fsSL https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/releases/latest/download/get.sh | sh
```

That installs Bigscreen Bridge, Plasma Glance, Plasma Ambient and Plasma Assist, and the suite's
own command `bigscreen-suite`. It needs `curl`, `sha256sum` and Python 3.12 or newer as `python3`,
which Plasma Bigscreen on KDE neon 24.04 has. Nothing asks a question, so it also works over ssh.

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
4. It writes `bigscreen-suite-update.timer` and its service to `~/.config/systemd/user/` and
   turns the timer on (see [updates.md](updates.md)).
5. It says what to do next: open Glance Settings, Ambient Settings and Assist Settings from the
   application list; in Home Assistant, add the Bigscreen Bridge integration through HACS and
   type the pairing code Bridge Status shows; run `plasma-assist setup`.

Downloads use HTTPS with the system's certificate checks, never anything weaker: `curl` gets
`--proto =https`, and the suite's command refuses any address or redirect that is not https://.

### Options

Options go after `sh -s --`; the same can be given as variables, for example in a script:

| Option | Variable | Effect |
| --- | --- | --- |
| `--only bridge,glance` | `BIGSCREEN_SUITE_ONLY=bridge,glance` | only these of `bridge`, `glance`, `ambient`, `assist` |
| `--no-auto-update` | `BIGSCREEN_SUITE_NO_AUTO_UPDATE=1` | every automatic update off: each component's and the suite's |
| | `BIGSCREEN_SUITE_VERSION=v1.2.3` | that release of the suite (and so its tested set) instead of the latest |

```sh
curl -fsSL https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/releases/latest/download/get.sh | sh -s -- --only glance,assist
```

### Running it again

Running the line again is safe and is the way to repair or complete an install. The suite's
command is replaced only by a newer or equal release; a component that is already at its tested
release or newer is left as it is ("already installed; left as it is"), because its own updater
keeps it current and the suite never installs an older release over a newer one. A component
that is missing, or one whose install failed, is installed.

### What is not installed

- **bigscreen-remote** (the air remote daemon): its releases publish no `SHA256SUMS` and no
  installer file the suite could check, and it needs a CEC adapter and the `input` group.
  Install it with the line in [its README](https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote#install).
  `--only remote` says so and stops.
- **The Home Assistant integration** runs in Home Assistant, not on the television: HACS, Custom
  repositories, `https://github.com/Plasma-Bigscreen-Suite/ha-bigscreen-bridge`, type
  Integration.
- The applications (Stremio TV, Couchside, VacuumTube, Flimmer) are Flatpaks and are not touched.

## One component, with one line

Each component has its own line, which installs its latest release, checked against that
release's `SHA256SUMS`, without the suite:

```sh
curl -fsSL https://github.com/Plasma-Bigscreen-Suite/plasma-glance/releases/latest/download/get.sh | sh
curl -fsSL https://github.com/Plasma-Bigscreen-Suite/plasma-ambient/releases/latest/download/get.sh | sh
curl -fsSL https://github.com/Plasma-Bigscreen-Suite/plasma-assist/releases/latest/download/get.sh | sh
curl -fsSL https://github.com/Plasma-Bigscreen-Suite/bigscreen-bridge/releases/latest/download/install.sh | sh
```

Each takes `sh -s -- --no-auto-update`. The suite's `status`, `update`, `doctor` and `uninstall`
work for components installed this way too: they read what each component wrote for itself.

## The command

```sh
bigscreen-suite status            # versions, services, update timers, last updates, staged releases
bigscreen-suite status --json
bigscreen-suite update            # ask each component's own updater, and the suite's, to run now
bigscreen-suite doctor            # look for known problems; each comes with its fix
bigscreen-suite install [--only a,b] [--no-auto-update]
bigscreen-suite uninstall [--only a,b]
```

`status` reads each component's own records (its `current` link, its `update-state.json` or
`state/update.json`, its unit states); the suite keeps no copy of them.

`doctor` looks for the problems televisions have had: an update timer that is missing, or off
(reported, not changed: it may be off on purpose); a service that failed; a settings folder or
credentials file that other users can read, or that belongs to root after an installer was run
with sudo; programs built for a newer Qt than the television has (the component's installer then
builds it from source, which needs development packages), or Assist's overlay missing for the
same reason; the bridge not seeing a component that runs, or a bridge too old to know the
components. It only reads; exit status 1 when it found a problem.

`uninstall` runs each component's own uninstaller (`install.sh --uninstall` inside the installed
release) and then removes the suite's command, timer and folder. The bridge has no uninstaller;
the suite prints the commands that remove it. Settings in `~/.config` are kept.

Exit status: 0 done; 1 something failed (the output says what); 2 a usage error, or run as root;
3 a download did not match its checksum; 75 another `bigscreen-suite` command was running.

## Flatpak

A Flatpak is the usual "one click" install on Plasma. It was assessed for each part and is not
built; none of the components fits it without losing what it is for.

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
