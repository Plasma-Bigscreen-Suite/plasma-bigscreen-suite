# Repository inventory

Read from source on 2026-12-05 (`main` of each repository). "Concern" lists what the audit found
that is wrong or risky today, whether or not this project fixes it.

## bigscreen-bridge

- **Does:** one asyncio Python process (aiohttp, dbus-next, optional aiomqtt) run as a systemd
  user service. WebSocket `/ws` with bearer tokens, `POST /pair` (8-character code, per-client
  tokens stored as hashes), `GET /health`, mDNS `_bigscreen-bridge._tcp`. Whole-state snapshots
  pushed on change; requests `{id, command, ...}` with a per-connection idempotency cache.
- **Has:** application focus and launch from a fixed list of four Flatpak ids; KWin script that
  reports windows; per-application control hooks (D-Bus `Execute(s) -> s` or a Unix socket);
  generic MPRIS; volume (`wpctl`), display power (`kscreen-doctor --dpms`), lock; pause and resume
  with receipts (`sessions.py`: pauses only what plays, resumes only what it paused and only if
  the content is unchanged); LedFx and HyperHDR lights; optional MQTT mirror; `bigscreen://` links;
  nightly updater with checksum, wait-while-playing, health check and rollback.
- **Reusable as is:** pairing, discovery, transport, launch, focus, media control, hook base
  classes, updater.
- **Needs extension:** component hooks for Glance, Ambient and Assist; `components` and `features`
  in the snapshot; `event` frames; owners on interruptions and a local D-Bus interface for them;
  a local request path for components.
- **Missing:** events, explicit capability discovery, any overlay/screensaver/assistant command,
  idle detection, a command channel for programs on the television (the session-bus interface is
  read-only).
- **Maintained:** yes, released daily from `main`.
- **Concern:** no TLS and the installer binds `0.0.0.0` (intended for a trusted LAN); one request
  at a time per connection and a global lock, so a 25-second launch blocks other commands; a
  focused overlay makes `active_app` null; updater and installer still name the old owner
  (`shreyasajj/...`) and work only through GitHub's redirect; the suspend/shutdown code is not
  reachable from any command; coverage gate off.

## ha-bigscreen-bridge

- **Does:** Home Assistant integration `bigscreen_bridge` (HACS, `local_push`): config flow with
  zeroconf, pairing code and re-authentication; one WebSocket per television; media players for
  the television and for Stremio, Flimmer and VacuumTube; sensors, binary sensors, switches,
  lights, scenes; diagnostics with the token redacted.
- **Reusable as is:** connection, pairing, device model, multiple televisions.
- **Needs extension:** actions (it registers none), events (it handles only `state` and `result`
  frames), `button`, `select` and `event` platforms, entities created per reported component,
  camera entity → signed stream URLs.
- **Missing:** options flow (needed for the URL the television uses to reach Home Assistant),
  entity translations, tests of its own (they live in the bridge repository and use a simplified
  config entry).
- **Maintained:** yes.
- **Concern:** rejects any `protocol` other than 1, so the bridge protocol can only grow
  additively; application ids are hard-coded in about eight places; manifest URLs, CI and docs
  name the old owner; coverage gate off; minimum Home Assistant version in `hacs.json` (2024.11)
  is untested.

## bigscreen-remote

- **Does:** grabs the air remote with evdev, re-emits through uinput, supervises `cec-client` for
  volume, power and wake, runs programmable buttons (keys, argv command without a shell, CEC,
  nothing) per focused application with tap, hold and repeat; settings app over D-Bus; KWin script
  for the focused application; nightly updater.
- **Reusable as is:** everything; it is the only place a remote button is interpreted.
- **Needs extension:** a `dbus` action type; conditions on live state so one button can act on
  context.
- **Missing:** double press.
- **Maintained:** yes, 100% coverage gate enforced.
- **Concern:** any session-bus peer can call `Settings.Apply` and so set a command that runs as
  the user; updates are not checksummed; the updater names the old owner; the installer disables
  Bigscreen's own input handler (gamepads).

## stremio-tv

- **Does:** one Qt 6 process: libmpv video item under a transparent QtWebEngine view running a
  vanilla JavaScript interface; QWebChannel objects for the shell, mpv, MQTT and bridge control.
  Kiosk fullscreen. Flatpak.
- **Control surface:** D-Bus `io.github.shreyasajj.StremioTV.Control` `Execute(s) -> s`:
  `get_state`, `focus`, `open`, `play`, `pause`, `stop`, `seek`. An open pull request adds the
  `StateChanged` signal and `browse`. Optional MQTT discovery. No URL scheme.
  Since the audit it also publishes an MPRIS player,
  `org.mpris.MediaPlayer2.io.github.shreyasajj.StremioTV` (its `docs/mpris.md`).
- **Reusable as is:** the control hook is enough for the interruption manager and for Assist
  through the bridge.
- **Needed extension at the audit, both done since:** MPRIS (so Ambient and other desktop tools
  see it); structured season and episode numbers.
- **Behaviour that shapes the design:** it pauses and releases the audio device when its window
  is deactivated, and waits for OK to resume. Passive overlays therefore must not take focus, and
  a fullscreen experience needs the interruption manager to resume it.
- **Maintained:** yes.
- **Concern:** the required end-to-end check is flaky on `main` and fails on all four open pull
  requests; no lint and no coverage; three different version numbers; the phone-setup page binds
  all interfaces while it is open; `--device=all` in the Flatpak.

## couchside

- **Does:** PySide6/QML Music Assistant client. Playback is a supervised Sendspin daemon, which
  publishes MPRIS (`org.mpris.MediaPlayer2.Sendspin.instance<pid>`: title, artist, album, length,
  status; position does not tick; no art). Control hook on D-Bus for navigation only.
- **Reusable as is:** its MPRIS feed is what Ambient shows as "now playing".
- **Maintained:** yes; 752 tests, 89.7% line coverage measured locally, none measured in CI.
- **Concern (urgent):** the update feed and Flatpak repository URLs still point at the old
  owner's GitHub Pages site, which returns 404 since the move to the organization, so installed
  copies cannot update and the daily release job will rebuild every day. Three unrelated version
  numbers. Classic branch protection instead of the shared ruleset.

## VacuumTube (fork)

- **Does:** upstream Electron YouTube TV client; the fork adds about 550 lines: a control hook on
  `$XDG_RUNTIME_DIR/bigscreen-bridge/vacuumtube.sock` (`get_state`, `focus`, `open`, `play`,
  `pause`, `stop`, `seek`, `volume_set`, `volume_mute`). MPRIS comes from Chromium.
- **Maintained:** fork is 4 commits ahead of upstream and merges it regularly.
- **Concern:** no CI and no releases; the television runs Flathub's build with a hand-built
  overlay that must be rebuilt after every Flathub update; one fix exists only on a branch.

## filmmer (mirror of jclsn/flimmer)

- **Does:** Qt IPTV player. `main` carries no code of ours and is 8 commits behind upstream.
- **Control surface:** only in open pull request #6 (`io.github.jclsn.Flimmer.Control`:
  `get_state`, `focus`, `list_channels`, `select_channel`, `play`, `pause`, `stop`), which is based
  on a branch upstream closed and needs rebasing onto upstream's sources refactor.
- **Concern:** nothing of ours can be gated or released until that pull request is rebased and
  either accepted upstream or carried on a designated branch; 27 branches, several stale.

## Shared CI (shreyasajj/ci)

Reusable workflows and actions: lint table, unit/component/integration levels, combined coverage
gate, a release per green push to the default branch, Dependabot auto-merge through a GitHub App,
CodeQL fix pull requests. Adoption at audit: remote (gate on), bridge and integration (gate off),
Stremio TV, Couchside, VacuumTube and filmmer not yet.
