# How the television stays up to date

Glance, Ambient, Assist and the suite's own command each update themselves, and so does the
bridge. Each component has its own updater, its own user timer and its own on/off setting; the
suite never replaces them. All of them work the same way:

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
| Bigscreen Bridge | 03:00 + up to 1 h, `bigscreen-bridge-update.timer` | no | no | no (it never switches during playback) | `systemctl --user start bigscreen-bridge-update.service` |

What "in use" means: Glance waits while it shows something; Ambient while it shows pictures that
were asked for (pictures it shows by itself because the television is idle do not hold it back);
Assist while it listens or answers; the bridge while something plays. The details are in each
component's README.

`bigscreen-suite update` starts every installed component's own updater
(`systemctl --user start --no-block <component>-update.service`) and the suite's, and returns;
`bigscreen-suite status` shows what each did.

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
   - the bridge's setting is on but its timer is disabled: enabled again;
   - enabled but not running (after a unit file was replaced, for example): started;
   - missing: reported with the component's install line, which puts it back. The suite does not
     write a component's units itself.

## Turning updates off, and on again

| | Off | On |
| --- | --- | --- |
| All, at install | `... get.sh \| sh -s -- --no-auto-update` | |
| Plasma Glance | Nightly update switch in Glance Settings, or `systemctl --user disable --now plasma-glance-update.timer` | the switch, or `systemctl --user enable --now plasma-glance-update.timer` |
| Plasma Ambient | Ambient Settings, Advanced, or `systemctl --user disable --now plasma-ambient-update.timer` | the switch, or `... enable --now plasma-ambient-update.timer` |
| Plasma Assist | Automatic updates switch in Assist Settings, or `systemctl --user disable --now plasma-assist-update.timer` | the switch, or `... enable --now plasma-assist-update.timer` |
| Bigscreen Bridge | `"update": {"auto": false}` in its config.json, or its installer with `--no-auto-update` | `"auto": true`, or its installer again |
| `bigscreen-suite` | `systemctl --user disable --now bigscreen-suite-update.timer` | `systemctl --user enable --now bigscreen-suite-update.timer` |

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
(only a release that failed) and `~/.local/share/bigscreen-suite/state/update.json`.
