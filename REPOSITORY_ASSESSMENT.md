# Repository assessment

The revision column identifies the default-branch checkout inspected on 7 December 2026. Tags are the highest local version-sorted tags fetched in the inventory. A tag alone does not establish that a release asset works. The organization contains twelve repositories, including its profile. The ten repositories below the umbrella and profile have independent release or upstream lifecycles.

| Repository and revision | Latest tag | Ownership, interfaces and installation | Contributor assessment and disposition |
|---|---|---|---|
| .github a3dc509 | none | profile/README.md renders the public organization page. No runtime or workflow. | Keep separate for GitHub discovery. The profile already explains independence. |
| plasma-bigscreen-suite 16ce267 | v0.4.2 | versions.toml, get.sh, zipapp, user timer, contract kit and private-bus harness. Consumes releases and delegates to their installers. | Keep as integrator. Read src/bigscreen_suite/manage.py before relying on uninstall recovery. Distinguish service combinations tested from app pins. |
| bigscreen-bridge 5ed1afc | v0.7.0 | Async Python service, systemd user unit, local URI entry point, paired WebSocket, hook/MPRIS/KWin adapters, optional MQTT. Own updater checks playback and health. | Keep coordination here. server.py is 1,122 lines. Trace a command through deep_links.py, hooks.py and sessions.py before extracting any handler. |
| ha-bigscreen-bridge 949ee27 | v0.10.1 | HACS custom component. Config flow and coordinator feed HA entities and services from the bridge. Its own tests use a fake peer. Real-peer tests live in the TV bridge, but its tests/integration/test_ha_config_flow.py replaces much of HA's config flow with mocks (R6-21 in [AUDIT_TRACKER.md](AUDIT_TRACKER.md)). | Keep separate for HACS and HA's Python lifecycle. The current tree has button.py, select.py, services.yaml and local tests. The old architecture inventory describes an earlier implementation. |
| bigscreen-remote 2a72730 | v0.6.2 | User service reads evdev, re-emits keys via uinput, dispatches per-app actions and CEC commands. get.sh, install.sh, uninstall.sh and udev rules cross the user/device boundary. | Keep the input boundary independent of network and UI services. Trace a key from preset to action before editing the 665-line ui/Main.qml. Hardware mapping requires a named remote. |
| plasma-glance 10b97ec | v0.5.2 | C++ Qt service, control CLI and QML surfaces for notifications, video, cameras and controls. Layer-shell integration and source approval belong here. Released installer and user updater. | Keep renderer separate. src/CMakeLists.txt separates core, CLI and service. Ordinary settings chrome overlaps Ambient. |
| plasma-ambient d8efd85 | v0.6.0 | Wayland idle watcher, inhibit tracking and a Qt photo/video surface. Scenic sources and optional Immich. Own installer and timer. | Keep idle policy separate from notification rendering. src/service/settingscontroller.cpp is 1,455 lines. Start a settings change with a single page plus its behavioral test. |
| plasma-assist 1e8c12b | v0.8.0 | Python voice pipeline, local push-to-talk/D-Bus, optional wake word and partial recognition, separate Qt overlay. User installer builds an environment and activates a release. | Keep microphone and HA pipeline ownership here. Separate audio, model installation and overlay failures in troubleshooting. overlay/src/core/settingsmodel.cpp is 1,195 lines. |
| couchside 61f06a4 | v0.11.0 | PySide6/QML client, Music Assistant, Sendspin, guest HTTP and a local control hook. Signed user Flatpak repository on Pages. | Keep the music client independent. Trace a guest action through core/guest_actions.py and core/guests.py. ui/controller.py is 1,814 lines. Avoid moving business rules into QML. |
| stremio-tv 429bc54 | v0.10.2 | Chromium UI, native QtWebEngine/libmpv, addon protocol and native control bridge. Arch-specific Flatpak bundles. | Keep the web/native boundary. Browser component tests simulate the native shell. The real binary has its own integration suite. Upstream names in addon metadata have external meaning. |
| VacuumTube 914bc61 | v100.0.1 | Electron upstream fork with a Unix-socket control hook and a user overlay on the Flathub build. Fork-owned tooling has its own npm lock. | Keep overlay patching isolated. Test both app.asar reconstruction and default npm test discovery. Distinguish upstream Electron, fork tooling and the actually installed Flathub runtime. |
| filmmer 6998bda | none | Flimmer Qt IPTV client for TVHeadend/M3U/XMLTV. Arch and Flatpak packaging. External Bigscreen UI can be bundled from a gitlink. Local channel-control changes are in open PR 6. | Retain upstream identity and avoid depending on an unreleased hook. PR 4 also changes playback UI. Organization repository spelling differs from upstream application name. |

## Reading the compatibility matrix

At this revision the umbrella pins Bridge 0.4.1, Remote 0.6.0, Glance 0.3.0, Ambient 0.2.0, Assist 0.3.0 and HA 0.7.0. It also records Stremio 0.8.1, Couchside 0.10.0 and VacuumTube 100.0.0. Flimmer is commented out. The application section explicitly disclaims cross execution. Couchside's ref identifies a signing key and a moving repository; the umbrella's check of that key was bypassable (R6-03 in [AUDIT_TRACKER.md](AUDIT_TRACKER.md)). That key establishes signer identity, not installation of the exact version in the table.

The existing docs/architecture.md records a dated reference television inspection. Claims about no VacuumTube CI/releases and HA entity/test absence should only be read as historical. The live assessment above is tied to source revisions. Full per-dependency provenance, artifact reproduction and physical validation remain open.

## Release and build history

The release API returned no published release for Flimmer or the profile. VacuumTube has v100.0.0 and v100.0.1 for the bridge overlay. While the checkouts were under test, the release feed listed Bridge v0.7.1, Ambient v0.6.1 and Assist v0.8.1 beyond the originally fetched tag inventory. This illustrates why a claim about compatibility needs the exact version pair and revision.

The fetched default-head workflows reported success for Flimmer, Stremio, VacuumTube, Remote, Couchside, HA, Assist, Ambient and Bridge. Glance's unit setup job failed at its inspected head, and the umbrella's report job failed at its inspected head. The profile had no run. These historical results are distinct from current audit-branch CI.

## Branding follow-up, 8 December 2026

The source assessment above retains its original revisions. A subsequent README-only inspection of all twelve default branches confirmed Velune display branding in the profile and seven core-project introductions. Stremio TV, VacuumTube, Couchside and Flimmer retain their application names. The umbrella default branch is now at 23beaa6; its only change after the assessed 16ce267 is README branding. The central audit incorporates that change. This follow-up does not claim a repeated full source or dependency audit of the other repositories.

## Second-pass source scopes, 8 December 2026

These are the default revisions refreshed for this pass. The scopes below identify what was actually read; they do not claim exhaustive renewed inspection of every file or dependency. No additional finding in a limited scope is not a security certification.

| Repository | Default revision | Second-pass scope | New confirmed findings |
|---|---|---|---|
| .github | 926dd8d | Profile, naming transition, contribution and testing claims | None in this documentation pass |
| plasma-bigscreen-suite | 23beaa6 | Installer state, fetch, uninstall, self-update and existing audit PR overlap | Existing findings remain; exhaustive own-removal and concurrent-updater fault coverage remains open |
| bigscreen-bridge | c8e5fa6 | Pairing storage/reload, authorization, WebSocket command and push paths, updater extraction and recovery | LRS-26 |
| ha-bigscreen-bridge | 59d0766 | Client handshake, pending commands, pairing errors, update entity and reconnect boundary | None newly reproduced; malformed reply coverage remains a follow-up |
| bigscreen-remote | e0dfcd6 | Installer/uninstaller, self-update delegation, input-handler handoff and unit ownership | LRS-21 |
| plasma-glance | b936d21 | Installer/uninstaller, staged activation, updater and trusted HTTP redirect/size handling | LRS-23; missed R6-05 (install rollback) |
| plasma-ambient | 0096402 | Installer/uninstaller, staged updater, HTTP redirect policy, file replacement and limits | LRS-24; missed R6-14 (Immich key on redirect) |
| plasma-assist | ececc35 | Uninstaller, release activation, staged/offline updates and GitHub download adapter | LRS-22 |
| couchside | 61f06a4 | Guest/admin endpoint gates, body and image limits, guest offer handling and pairing-log tail | No new reproduced finding; existing guest-recency PR remains necessary. Missed R6-20 (guest WebSocket slots) |
| stremio-tv | 429bc54 | Standalone updater and existing checksum PR, web UI HTML insertion and native/browser boundary | No additional reproduced finding; native renderer validation remains open. Missed R6-12 and R6-13 (native bridge) |
| VacuumTube | 914bc61 | Overlay update/rollback scripts, control socket ownership, permissions, limits and upstream Electron settings | No additional reproduced finding; do not classify upstream settings alone as a verified exploit |
| filmmer | 6998bda | HTTP authentication and origins, stream relay/recorder, supported Qt build and real HTTP test fixtures | LRS-25, LRS-27, LRS-28 |
