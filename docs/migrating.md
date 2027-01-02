# Moving a television to another system

For a television PC with an Intel or AMD processor (x86_64) and UEFI firmware that runs the suite on
KDE neon and is to move to Fedora KDE 45 or Nura v26.12.

**This is a test procedure, not a proven recipe.** The suite has never been run on a real Fedora or
Nura television. On Fedora 45 it has run in a real Bigscreen session, but in an aarch64 virtual machine
with virtual graphics, and on x86_64 in containers only; on Nura not at all. That is why everything
happens on a second drive, and the working one stays as it is.

What to expect today ([platforms.md](platforms.md) has the details):

| | Fedora KDE 45 | Nura v26.12 |
| --- | --- | --- |
| Bridge (Home Assistant) | worked in the virtual machine, without a real Home Assistant | untested |
| Assist | 0.10.1 and newer worked there; [older ones do not start](platforms.md#fedora-kde-45) | untested |
| Remote | **does not work yet** with Fedora's Python 3.15 ([why](platforms.md#fedora-kde-45)) | untested |
| Glance | worked there; built from source on the television | untested; must be built from source |
| Ambient | worked there, built from source; its prebuilt program ran in an x86_64 container | untested; must be built from source |
| Applications (Flatpak) | Stremio TV and VacuumTube started there; playback untested | untested |

If you need the remote's extra buttons or CEC volume, do not move to Fedora 45 yet: wait for a release
of Remote that works with its Python. You can still test the rest. There is a
[workaround](platforms.md#fedora-kde-45); it changes `python3` for everything the user runs.

You need a second drive (an internal one or a fast USB SSD), a USB stick for the installer, a
keyboard, and some place other than the television to keep the backup.

## 1. Back up

Do this on the running KDE neon system, as the television's desktop user.

**Write down what works now**, to compare with later:

```sh
mkdir -p ~/tv-before && cd ~/tv-before
bigscreen-suite status > status.txt
bigscreen-suite doctor --verbose > doctor.txt
bigscreen-suite probe --json > probe.json
wpctl status > sound.txt
```

If there is no `bigscreen-suite` command because you installed the components one by one, use the
[two downloaded programs](platforms.md#ask-your-own-system) instead.

**What to keep.** These are the default places. If you set `XDG_CONFIG_HOME` or `XDG_DATA_HOME`,
all but the bridge's and the applications' are there instead.

| What | Where |
| --- | --- |
| Bridge: identity, token, port, update setting | `~/.config/bigscreen-bridge/config.json` |
| Bridge: paired Home Assistant clients | `~/.config/bigscreen-bridge/clients.json` |
| Bridge: the certificate Home Assistant remembers | `~/.config/bigscreen-bridge/tls.crt`, `tls.key` |
| Remote: buttons, receiver, CEC; your own presets; lights | `config.toml`, `presets.toml`, `lights.toml` in `~/.config/bigscreen-remote/` |
| Glance: settings, trusted addresses | `~/.config/plasma-glance/settings.json` |
| Ambient: settings; Immich address and key | `settings.json`, `secrets.json` in `~/.config/plasma-ambient/` |
| Ambient: scenery you downloaded (can be large; can be downloaded again) | `~/.local/share/plasma-ambient/offline-scenery/` |
| Assist: settings; Home Assistant address and token; optional parts | `settings.json`, `credentials.json`, `extras` in `~/.config/plasma-assist/` |
| Stremio TV | `~/.var/app/io.github.shreyasajj.StremioTV/` |
| Couchside | `~/.var/app/io.github.shreyasajj.Couchside/` |
| VacuumTube | `~/.var/app/rocks.shy.VacuumTube/` |

Close the applications, then:

```sh
cd ~
(
    umask 077
    set --
    for folder in .config/bigscreen-bridge .config/bigscreen-remote .config/plasma-glance \
        .config/plasma-ambient .config/plasma-assist .local/share/plasma-ambient/offline-scenery \
        .var/app/io.github.shreyasajj.StremioTV .var/app/io.github.shreyasajj.Couchside \
        .var/app/rocks.shy.VacuumTube tv-before; do
        [ -e "$folder" ] && set -- "$@" "$folder"
    done
    tar -czpf suite-backup.tar.gz "$@"
)
tar -tzf suite-backup.tar.gz | head
```

Copy `suite-backup.tar.gz` off the television. **It contains tokens and keys**: whoever has it can
control the television and use your Home Assistant token. Keep it somewhere private.

Not in the backup, on purpose:

- `~/.local/share/bigscreen-suite` and the other programs in `~/.local/share`. They are installed
  again. Programs and Python environments from one system must not be copied to another.
- Plasma's own settings, Wi-Fi and Bluetooth. Set those up again. Bigscreen Remote has no pairing of
  its own: it finds the receiver by the USB ID in `config.toml`. If you use a Bluetooth remote, pair
  it again in the system's settings.
- Whether automatic updates are on for Glance, Ambient, Assist and Remote. That is the state of a
  systemd timer, not a file; check it in step 5.

An image of the whole drive, made with a tool you trust, is a good extra safety net.

## 2. Install the new system on the second drive

1. Shut down. If you can, **unplug the KDE neon drive** while installing, so the installer cannot
   touch it. If you cannot, check the name and size of the drive twice before you confirm.
2. Install the new system on the second drive, as described below. **Use the same user name as
   before.** The bridge's `config.json` holds a full path with your home folder in it.
3. Reconnect the old drive. Choose the drive to start from in the firmware's boot menu, or change
   the boot order in the firmware's settings. An installer may put its own system first.

**Secure Boot.** Fedora is meant to start with Secure Boot on. A Nura image you built yourself will
probably need it off. Neither was checked on a television. If you change the setting, write down
what it was, because you may want it back for the old drive.

### Fedora KDE 45

Fedora has no Bigscreen edition. Install the Fedora KDE Plasma Desktop edition, update it, and add
Plasma Bigscreen:

```sh
sudo dnf upgrade
sudo dnf install plasma-bigscreen
```

Restart, and choose the Plasma Bigscreen session on the login screen.

Glance is built on the television, so it needs these build tools. The last line is what Bridge Status
and Assist need:

```sh
sudo dnf install cmake gcc-c++ qt6-qtbase-devel qt6-qtdeclarative-devel \
    qt6-qtmultimedia-devel qt6-qtwayland-devel layer-shell-qt-devel \
    bigscreen-ui pipewire-utils wireplumber
```

Home Assistant reaches the bridge on the ports 8765 and 8766. If it cannot, the
[firewall](platforms.md#fedora-kde-45) may be in the way.

### Nura v26.12

There is no Nura image with Plasma Bigscreen to download. Build one with `pmbootstrap` on another
Linux computer: device `generic-x86_64`, user interface `plasma-bigscreen`. Start from
[Nura's install page](https://nura.eco/install/) and
[Plasma Bigscreen's page](https://plasma-bigscreen.org/get/), then write the image to the second
drive.

Things to know, all from reading the code and none tried on Nura:

- `curl` and `python3` must be there for the suite. Whether the image has them was not checked.
- The installers of Glance, Ambient, Assist and Remote call `sha256sum` with options that the small
  version from busybox may not know. If one stops with a checksum error although the download is
  fine, installing the `coreutils` package should help. Do not skip the check.
- `~/.local/bin` may not be on your `PATH`. The suite prints the line to add.

## 3. Look before you install

Start the Plasma Bigscreen session on the new system. In a terminal there, or over ssh as the same
user, follow [Without installing anything](platforms.md#ask-your-own-system). Then check:

- `session.state` should be `bigscreen-running` in the probe's output;
- in `doctor --json`, look at the `state` of each component. For `blocked`, `unmet` says why.
  `root_steps` lists what an administrator still has to do.

Stop here if Bigscreen itself is not running properly; the suite cannot fix that. On Fedora,
Remote before 0.11.5 is reported as blocked (`python.no-dbus-next`) and does not work.

## 4. Restore the settings, then install

Restore first. The installers keep settings they find, so the bridge keeps its identity and its
pairing with Home Assistant.

```sh
cd ~
tar -xzpf /path/to/suite-backup.tar.gz
chmod 700 ~/.config/bigscreen-bridge ~/.config/plasma-assist
chmod 600 ~/.config/bigscreen-bridge/config.json ~/.config/plasma-assist/credentials.json
```

Skip a file in the `chmod` lines if you never had it. Assist refuses credentials that other users
can read. If your user name changed, correct `monitor_path` in the bridge's `config.json`, and any
path in Remote's `config.toml`.

Then install. One line, as the desktop user, without `sudo`:

```sh
curl -fsSL https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/releases/latest/download/get.sh | sh
```

Options go after `sh -s --`:

| Option | Effect |
| --- | --- |
| none | Bridge, Remote, Glance, Ambient and Assist |
| `--only glance,ambient` | exactly these and nothing else |
| `--apps stremio-tv,couchside` | these applications as well |
| `--all` | every application as well |
| `--no-auto-update` | leave every automatic update off |

On Fedora 45, when the plan that `install` prints names a Remote older than 0.11.5, leave it out and install
it with its own line, which brings its latest release, not the one the suite was tested with:

```sh
curl -fsSL https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/releases/latest/download/get.sh | sh -s -- --only bridge,glance,ambient,assist
curl -fsSL https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote/releases/latest/download/get.sh | sh
```

Steps that need root are printed, never run. Run the printed commands yourself, log out and in if
you were added to a group, and run the same install line again. That is safe to repeat. More in
[install.md](install.md).

## 5. Check everything

Go from top to bottom; later steps depend on earlier ones. Write down what fails. Start with:

```sh
bigscreen-suite status
bigscreen-suite doctor
```

`doctor` gives a fix with each problem. For any component, its log is
`journalctl --user -u <name>.service -n 50`, for example `plasma-glance.service`.

### HDMI sound

- [ ] `wpctl status` lists the HDMI output, and it is the default (marked `*`).
- [ ] You hear sound from any video.

If not, choose the HDMI output in the sound settings, or run `wpctl set-default <number>` with the
number from `wpctl status`. Compare with `sound.txt` from the old system.

### Remote and CEC

- [ ] Arrows, OK, Back and Home work in Bigscreen.
- [ ] Your own button actions work.
- [ ] Volume changes the television or receiver, not the PC.
- [ ] With the television off, a press turns it on and switches to the PC.

On Fedora 45 only the first can pass with a Bigscreen Remote older than 0.11.5, which does not run there. The
receiver acts as a plain keyboard without it.

If buttons do nothing special, look at `bigscreen-suite doctor`: Remote needs the `input` group and
a writable `/dev/uinput`. To see what a button sends:

```sh
systemctl --user stop bigscreen-remote
~/.local/share/bigscreen-remote/venv/bin/bigscreen-remote keys
systemctl --user start bigscreen-remote
```

If volume and waking fail, check the CEC adapter with `bigscreen-suite probe --only cec`.
`cec.usb_adapters` should show it, and `cec.tools.cec_client` should be true. On Fedora `cec-client`
comes with the package `libcec`, on Nura with `libcec-tools` (`libcec` is only the library there).
Only one program can use the adapter at a time.

### Overlays

- [ ] Glance shows a message over a playing video:
  `plasma-glance show --notify "Test" --message "Can you see this?"`
- [ ] The quick menu opens and closes: `plasma-glance open tv-controls`, then Back.
- [ ] Ambient starts and stops: `plasma-ambient start`, then `plasma-ambient stop`.
- [ ] Ambient starts by itself after the idle time you set.
- [ ] Assist listens and shows its panel: `plasma-assist activate`.

If Glance or Ambient is missing, run its install line again and read why the build stopped.

### Playback

- [ ] Each application you use starts and plays a film with picture and sound.
- [ ] You are still signed in. If not, sign in again.
- [ ] A 4K film plays smoothly, and HDR looks as it did before, if you use it.

The Flatpak applications bring their own video decoders. Programs from the system's packages use the
system's, and Fedora may ship those without H.264 or HEVC hardware decoding; this was not checked on
Fedora 45. Adding a third-party repository for them is your choice. The suite never does it.

### Home Assistant

- [ ] `curl http://127.0.0.1:8765/health` answers on the television.
- [ ] The television's entities are available again in Home Assistant, as the same device.
- [ ] Play, pause and volume work from Home Assistant.
- [ ] Assist answers a question. If not, run `plasma-assist setup`.

With the restored settings, Home Assistant should recognise the television without a new pairing,
also when its address changed on the same network. If it is on another subnet, enter the new address
by hand. If it asks to pair again, open **Bridge Status** on the television, press OK on
the **Pairing** card and type the code into Home Assistant. A code lasts five minutes.

Bridge Status and Remote Settings need the KDE Bigscreen UI library. If they show only a message,
`doctor` says how to get it ([install.md](install.md#kde-bigscreen-ui)).

### Automatic updates

- [ ] `systemctl --user list-timers` lists `bigscreen-suite-update.timer` and one timer for each
  component.
- [ ] `bigscreen-suite update` starts the updaters; a few minutes later `bigscreen-suite status`
  shows the result.
- [ ] The next day, `bigscreen-suite status` shows a run from the night or the morning's start.
- [ ] After a restart of the PC, everything is running again.

If you had updates off for some components, turn them off again:
[updates.md](updates.md#turning-updates-off-and-on-again). After a system update that changes Qt,
run `bigscreen-suite doctor` once more.

Use the new system for a week or two before you give up the old drive.

## 6. When something goes wrong

### An update of a component failed

Usually there is nothing to do. The updaters check a new release before switching. If the
bridge, Glance, Ambient, Assist or the suite's own command does not answer afterwards, its updater
goes back to the previous release. `bigscreen-suite status` shows what happened. Bigscreen Remote
has no such automatic way back.

To go back to an older release yourself, name it. The version goes before `sh`, not before `curl`.
Leave automatic updates off, or the next night installs the newest one again:

```sh
curl -fsSL https://github.com/Plasma-Bigscreen-Suite/plasma-glance/releases/latest/download/get.sh |
    PLASMA_GLANCE_VERSION=v1.2.3 sh -s -- --no-auto-update
```

| Component | How to name the release |
| --- | --- |
| Glance | `PLASMA_GLANCE_VERSION=v1.2.3` |
| Ambient | `PLASMA_AMBIENT_VERSION=v1.2.3` |
| Assist | `PLASMA_ASSIST_VERSION=v1.2.3` |
| Remote | `BIGSCREEN_REMOTE_VERSION=v1.2.3` |
| Bridge | its `install.sh` with `sh -s -- --version 1.2.3 --no-auto-update` |

An older Bigscreen Remote refuses a `config.toml` that uses newer features; its README lists them.

### Start again, or remove the suite

```sh
bigscreen-suite uninstall                  # the components, the applications it installed, itself
bigscreen-suite uninstall --only glance    # only this
```

Settings in `~/.config` and the applications' data in `~/.var/app` stay, so a new install carries
on where you were. The bridge has no uninstaller; the suite prints the commands that remove it. If
an uninstaller fails, fix what it reports and run the same command again.

### Go back to the old drive

Shut down, choose the KDE neon drive in the firmware's boot menu, and put Secure Boot back if you
changed it. Nothing on that drive was changed, so the television is as you left it. Its updaters
then catch up.

If you paired Home Assistant again on the new system, the old drive does not know that pairing. Pair
once more with a new code from Bridge Status.

If the old drive no longer starts, install KDE neon again, then restore the backup and install the
suite as in step 4.

## 7. Switch for good

When the checklist has passed and stayed that way, either keep using the second drive or repeat
steps 2 to 5 on the internal one. Make a new backup first. Keep the old drive or its image for a
few more weeks. Before you give the drive away, erase it: it holds your tokens.

Please [report what worked](platforms.md#repeat-or-add-a-result), failures included. It would be the
first result from real hardware on these systems.
