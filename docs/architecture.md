# Architecture

Audited on 2026-12-05 against the `main` branch of every repository in the
`Plasma-Bigscreen-Suite` organization and against the reference television (KDE neon 24.04,
KWin 6.8.2 on Wayland, Qt 6.11.1, LayerShellQt 6.8.2, PipeWire, AMD Radeon 680M, 3840x2160).

This document records the architecture and reference television at the date above. For the
subsequent source inventory, component revisions and validation results, see the
[engineering audit](../AUDIT.md).

## 1. Historical repository inventory

| Repository | What it is | State at audit |
| --- | --- | --- |
| `bigscreen-bridge` | Python asyncio service on the television. Authenticated WebSocket for Home Assistant (pairing codes, hashed per-client tokens, mDNS), KWin window tracking and focus, application launch from a fixed list, per-application control hooks, MPRIS, volume, display power, pause and resume with receipts, optional MQTT, nightly self-update with checksum and rollback. | Released (v0.3.3), on the shared CI, coverage gate off. |
| `ha-bigscreen-bridge` | Home Assistant integration, domain `bigscreen_bridge`: config flow with zeroconf and pairing, one push connection per television, media players, sensors, lights, scenes. No actions, events, buttons or selects. Its tests live in the bridge repository. | Released (v0.6.0) through HACS, on the shared CI, coverage gate off. |
| `bigscreen-remote` | Python daemon: grabs the air remote (evdev), re-emits keys (uinput), CEC volume, power and wake, programmable buttons per focused application, settings app, nightly self-update. | Released (v0.4.1), shared CI with the 100% gate. |
| `stremio-tv` | Qt 6 process with libmpv under a QtWebEngine view running a JavaScript interface. Control hook on D-Bus. Pauses itself when its window loses focus. No MPRIS at the audit; it has since become an MPRIS player (its `docs/mpris.md`). | Released (v0.8.1) as a Flatpak; own workflow, no coverage, flaky end-to-end job. |
| `couchside` | PySide6/QML Music Assistant client; playback by a Sendspin daemon that publishes MPRIS. Control hook on D-Bus. Signed Flatpak repository on GitHub Pages with an in-app updater. | Own workflows, 89.7% line coverage measured locally. Update URLs broke when the repository moved to the organization. |
| `VacuumTube` | Fork of `shy1132/VacuumTube` (Electron, YouTube TV). Fork-owned control hook on a Unix socket, installed as an overlay on the Flathub build. | No CI, no releases, manual rebuild after every Flathub update. |
| `filmmer` | Mirror of `jclsn/flimmer` (Qt IPTV player). `main` has no fork code; the control hook is an open pull request that needs rebasing onto upstream's refactor. | Upstream's workflow; work happens as upstream pull requests. |

Couchside's guest-portal integration is between Couchside and an external portal. It is not a
suite contract and is not described in [contracts.md](contracts.md).


What each repository exposes, what is reusable, what is missing and what is wrong today is in
[inventory.md](inventory.md).

## 2. Reuse matrix

| Requirement of the original specification | Decision | Where |
| --- | --- | --- |
| Home Assistant gateway, pairing, discovery, multiple televisions, reconnection | Reuse unchanged | bridge, integration |
| Capability discovery | Extend: snapshot keys `components` and `features` | bridge |
| Events to Home Assistant | Extend: `event` frames derived from state changes | bridge, integration |
| Application launch, active application, volume, display power | Reuse unchanged | bridge |
| Media state and control of applications | Reuse: control hooks and MPRIS | bridge, applications |
| Playback interruption manager | Extend the existing receipts with owners and a local D-Bus interface | bridge |
| Remote buttons | Extend: `dbus` action and state conditions | remote |
| Overlay registration, stacking, fullscreen experiences | New, inside Glance (it is the only overlay engine) | `plasma-glance` |
| Voice assistant | New | `plasma-assist` |
| Screensaver and photo frame | New | `plasma-ambient` |
| Home Assistant actions and entities for the above | Extend | integration |
| Installer, version matrix, cross-repository tests, documentation | New umbrella | `plasma-bigscreen-suite` |

Not created: `plasma-bigscreen-core` (its services already exist in the bridge and the remote, and
a second service would compete with them) and `home-assistant-bigscreen` (it is
`ha-bigscreen-bridge`).

## 3. Decisions

1. **One local protocol.** The new components speak the bridge's existing application hook
   contract (`Execute(s) -> s` plus `StateChanged`). The bridge needs three more hook entries, not
   a second protocol. See [contracts.md](contracts.md).
2. **The bridge coordinates, media goes direct.** Camera video goes from Home Assistant straight
   to Glance over short-lived signed URLs that the integration creates; microphone audio goes
   from Assist straight to Home Assistant's `assist_pipeline/run` WebSocket; Immich photos go
   straight to Ambient. The bridge carries commands, state and events only (its frames are capped
   at 16 KiB and it runs one request at a time per connection).
3. **Glance holds no Home Assistant credentials.** It receives signed URLs and checks their
   origin against a trusted list. Assist needs a Home Assistant token for the voice pipeline;
   Ambient needs an Immich API key. Both are entered on the television and stored in a file with
   mode 0600 in a 0700 directory, the bridge's existing convention.
4. **Passive overlays use the layer-shell `overlay` layer with no keyboard interactivity and an
   empty input region.** Measured: the active window does not change. Only this layer is drawn
   above fullscreen windows in KWin.
5. **Fullscreen experiences take exclusive keyboard focus, and that deactivates the application
   underneath.** Measured: KWin makes the layer surface the active window. Stremio TV pauses
   itself on deactivation and does not resume by itself, so the interruption manager records the
   playback state before focus is taken and resumes afterwards (contracts, section 5). Stremio TV
   is not changed for this.
6. **Ambient is an ordinary fullscreen window**, so Glance and Assist (overlay layer) are above it
   without stacking rules of our own, and the real lock screen stays above everything.
7. **Events are derived by the bridge from state changes.** Components expose state only.
8. **Home Assistant has no partial transcription events** (its pipeline reports only start,
   voice start/end and the final text). Live captions come from an optional local streaming
   recognizer; the text Home Assistant returns is the command. Audio is sent once, so nothing is
   executed twice.
9. **Wake word**: local detection with microWakeWord by default (Apache-2.0 code; openWakeWord's
   stock models are CC BY-NC-SA and are not shipped). Home Assistant detection (`start_stage:
   wake_word`) is the second mode and streams continuously, so it is off until the user turns it
   on.
10. **Assist is not yet an `assist_satellite` entity.** That needs an audio path from the
    television into the integration. Version 1 runs pipelines as a WebSocket client and reports
    its state through the bridge; the satellite entity is tracked as future work.
11. **Dashboards.** A Home Assistant dashboard needs a web engine and a logged-in session. It is
    an optional build feature of Glance (Qt WebEngine), off in the default build; the native
    `tv-controls` experience covers the common controls without a browser.
12. **Native, small dependency set.** C++20, Qt 6 (Core, Gui, Quick, DBus, Network, Multimedia,
    WaylandClient) and LayerShellQt. No KDE Frameworks development packages are required, so the
    components build on a stock Plasma 6 system. Idle detection uses the `ext_idle_notifier_v1`
    protocol directly. Assist's audio and recognition service is Python, where the wake word and
    recognition libraries live; its overlay is C++/QML.
13. **Forks are gated on fork-owned code only.** `VacuumTube` merges upstream continuously; a
    100% gate over upstream's code would break on every merge.

## 4. Engineering standard for the three new repositories

Layout:

```
src/core/        logic without GUI or I/O: validation, state machines, queues, settings
src/service/     D-Bus endpoint, windows, network and system adapters
src/cli/         command-line client and URL handler
qml/             views only; no decisions in QML
tests/unit/      core, plain Qt Test
tests/component/ one adapter against a fake peer (private bus, local HTTP server, offscreen)
tests/integration/ the real binaries together (service + CLI + fake bridge, fake Home Assistant)
packaging/       get.sh, install.sh, systemd units, D-Bus service file, desktop file
docs/
```

- Build: CMake, `-Wall -Wextra -Werror` on our own code, Qt Test through CTest
  (`ctest --output-junit`), coverage with `--coverage` and gcovr writing Cobertura.
- CI: the shared CI (`shreyasajj/ci`) through hand-written jobs that end in the `test-level`
  action, one job per level, in a container that has Qt 6.8 or later and LayerShellQt; lint is
  clang-format and a QML lint; `report` with `gates: combined=100`. QML files cannot be measured
  and are kept free of logic for that reason.
- Releases: every push to `main` that passes CI (`next-version` → build → `publish`). Assets:
  `<name>-<version>-x86_64.tar.gz` (built against KDE neon's Qt), the source tarball,
  `get.sh`, `SHA256SUMS`.
- Binaries and Qt versions: a binary built against a newer Qt minor version does not load on an
  older one, and KDE neon moves Qt forward continuously. Each release tarball records the Qt and
  LayerShellQt versions it was built against (`BUILD-INFO`); the installer uses it only when the
  installed versions are at least those, and otherwise builds the release's source on the device
  (a tested path, not a fallback of last resort). The three repositories share one build image.
- Install, without root: `get.sh` puts a release under `~/.local/share/<name>/releases/<version>`,
  points `current` at it, and installs a launcher in `~/.local/bin`, systemd user units, a D-Bus
  activation file and a desktop file with the URL scheme.
- Auto-update, the organization's existing pattern (remote and bridge): a systemd user timer runs
  `<name> update` daily with a random delay. It follows the `releases/latest` redirect, never
  downgrades, verifies `SHA256SUMS`, installs beside the running release, switches only while the
  component's `State` is `idle`, checks `get_state` afterwards and switches back on failure.
  Failures retry with systemd's restart limits, then wait for the next day. `--no-auto-update`
  at install time leaves the timer off.
  A release that had to wait is applied at the next session start, wake from suspend or idle
  moment (contracts, section 11).
- Settings windows: each component installs a launcher entry ("Glance Settings", "Ambient
  Settings", "Assist Settings") for a window operated with the remote alone (contracts,
  section 10).
- Settings: JSON in `~/.config/<name>/`; secrets in a separate 0600 file. Every setting has a
  default, so a component runs with no configuration.
- Interface: sizes scale from a 1080p reference; an overscan-safe margin (default 5%) on every
  edge; one `motion` setting (`full`, `reduced`, `none`) honoured by every animation; Back always
  goes one step back.
- Logs go to the journal through Qt logging categories. URLs lose their query string and path
  tokens before they are logged.

## 5. Compatibility

| Component | Works without | Loses |
| --- | --- | --- |
| Glance | bridge | media pause on fullscreen; Home Assistant commands; entity-only requests |
| Glance | Ambient, Assist | nothing |
| Ambient | bridge | Home Assistant control |
| Ambient | Glance, Assist | nothing |
| Assist | bridge | state in Home Assistant, button from Home Assistant |
| Assist | Glance | "show the camera" style commands answer that Glance is not installed |
| Stremio TV, Couchside, VacuumTube, Flimmer | all of the above | nothing; no change in behaviour |
| bridge, integration | any component | that component's entities and actions are not created |
| bigscreen-bridge, bigscreen-remote services | KDE Bigscreen UI, Kirigami, Qt Quick | nothing: no service imports them |
| Remote Settings, Bridge Status (releases that adopt KDE Bigscreen UI) | KDE Bigscreen UI, or a copy built for another Qt | the screen: it shows a message naming `bigscreen-suite doctor` instead; the service keeps working |

The library's pin, where it comes from and its tested set: [install.md](install.md#kde-bigscreen-ui)
and [contracts.md](contracts.md), section 13.

## 6. Known limits

- A visible overlay takes the video off direct scanout while it is shown; overlays are unmapped
  when idle for that reason.
- Cameras that Home Assistant serves over WebRTC only have no HLS stream: Glance shows MJPEG or
  snapshots for them. A WebRTC backend is future work.
- Whether a passive overlay leaves a playing Stremio TV untouched is verified for focus (the
  active window does not change); the run with Stremio TV actually playing is listed in the
  validation log in the README until it has been done on the television.
