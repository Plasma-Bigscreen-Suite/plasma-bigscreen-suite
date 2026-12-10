# Behavioral validation

All television and Home Assistant interactions in these runs used test environments. CI results have a separate column in AUDIT_TRACKER.md. A local pass and an available test file are different levels of evidence.

| Behavior | Evidence from this run | Remaining validation |
|---|---|---|
| Full uninstall after two app failures | New assertion failed before the fix because Stremio was skipped. With the fix the test requires both failure messages, retained ownership and successful retry. On PR 11, 674 tests passed and combined line coverage reached 100%. | Real Flatpak removal errors, particularly partially completed remote deletion. |
| Update pin fallback | Before PR 12, simulated HTTPS 503 produced a bundle hash. On the fixed branch, 200 and 404 still work, 503 aborts before the bundle request. Full run 676 passed, 100% coverage. | Actual GitHub service interruption is unnecessary to validate HTTP branching. Verify signed provenance separately. |
| HA reconnect, entities and commands | HA's tests/unit and tests/component passed 191 tests on 3.14. The bridge passed 903 unit/component tests on 3.12 with MQTT installed. With both real default-branch checkouts and the bridge HA lock, 357 integration tests passed; the bridge's tests/integration/test_ha_config_flow.py replaces much of HA's config flow with mocks (see R6-21 in [AUDIT_TRACKER.md](AUDIT_TRACKER.md)). | Hardware KWin/CEC, production TLS configuration and prior-version HA combinations. |
| Remote input | 897 tests passed with pytest on 3.12 after building evdev with CC=gcc. Includes input synthesis and isolated service fixtures. | Receiver removal during key-down, CEC adapter re-enumeration after suspend and permissions after login. |
| Voice and audio | Assist unit/component initially yielded 1,007 passed, five failed and one skipped. Two real-install variants scrub the proxy environment while downloading packages. Three recognizer failures occurred without the wakeword extra. The recognizer module rerun with that extra yielded ten passed and one skipped. | Actual microphone capture, PipeWire routing, competing speakers, wake word false positives and native overlay. Rerun installer behind the supported network configuration. |
| Guest search and queue | The Python 3.13 Couchside suite initially produced 933 passes, four skips and one eviction failure. Exact survivor assertions fail on the old set implementation. PR 36 produced 934 passed and four skipped offscreen. | Enforce CI's no-skips environment and exercise real Flatpak deployment. Confirm discovery, playback and group changes with Music Assistant. |
| Stremio remote navigation | Original npm test produced 83 passing unit tests and 469 of 471 passing component runner entries. Trailer iframe initialization raised a storage error. PR 53 passed 83 unit and 471 component tests in Chromium. | Native libmpv, QtWebEngine, video decode and focus return after dismissal in a real session. |
| VacuumTube overlay | Original npm test counted 147 passes and one helper failure. PR 6 discovered the 146 actual tests and all passed. Includes shell installer, socket controls and archive reconstruction. | Run against the installed Flathub build after a runtime update. Confirm microphone prompt and user revocation. |
| Glance/Ambient/Assist overlay/Flimmer/native Stremio | CMake configuration was attempted for each. All stopped at Qt6 package discovery on the audit host; that was the host's environment, since Glance, Ambient and Flimmer build and test on KDE neon with Qt 6.11, and the audit never built or ran Glance or Ambient beyond installer harnesses (verification round, [AUDIT_TRACKER.md](AUDIT_TRACKER.md)). Source and test inspection only for the native renderers locally. | Build in a supported Qt/KDE image, exercise a real session on both architectures where shipped, check GPU decode, idle inhibit, lock, unlock and suspend. |
| Profile, localization and accessibility | Organization profile read. Three native settings surfaces were inspected for direct text and key routing. | Translation extraction, screen-reader tree, long labels, focus restoration and remote-only paths in the actual runtime. |

## Failure injection and test quality

The suite already has useful mutants and private-bus tests. The uninstall bug survived its test suite because its single-app failure test asserted an exit code and message without checking subsequent apps or retry state. The checksum case missed HTTP failure classification. The tests added to these two PRs were run against unfixed code. No general mutation score was measured.

Cross tests explicitly include refusing a locked screen, absent component response, HA reconnect, source fallback, preservation of user playback changes and simultaneous Assist/Glance. An assertion against a loopback peer does not establish compositor stacking, an actual frame from the GPU, or audio reaching a speaker. Record service-owner changes, visible focus, requested stream identity and post-recovery playback on hardware, including on the second reconnect.

The umbrella fake startup test sampled a D-Bus name and a buffered readiness message in one assertion. Those events can arrive in different orders. PR 13 checks that the service owns the name while running and checks its output after the service task finishes. Error reporting remains asserted.

On the timer-control branch, both injected systemctl failures reproduced before the fix. All 16 suite installer component tests passed afterward. On the launcher branch, the original installer replaced a dangling user-owned symlink. All 14 self-update component tests passed after the fix. The Assist integration suite separately passed 21 tests, including HA unavailability and voice interruption recovery on a private bus.

The new Assist installer fixture passed both pip/venv and uv installation on the managed proxy. With the wakeword extra installed, all 1,033 executed Python tests passed and one skipped. The stricter local combined line-and-branch threshold remained at 99.93% (three uncovered branches). An additional 22 Assist contract checks passed on private buses. The release download fix passed all 675 umbrella tests with 100% combined line coverage, including normal and interrupted responses from a loopback TLS server.

## Second-pass failure injection and native tests

All new reproductions ran in disposable Linux ARM64 containers. The Python environment used Python 3.12.16; native tests used Debian 13, Qt 6.8.2 and GCC 14.2. No host session bus, display, microphone, input device or production service was exposed to the containers.

| New behavior | Before repair | After repair | Remaining validation |
|---|---|---|---|
| Remote uninstall after failed timer/service stop | Both new cases returned success and removed installed files | `PYTHONPATH=src python -m pytest -q -p no:cacheprovider tests/component/test_install.py`: 57 passed as UID 1000, zero skips | Actual input/CEC device release under a user systemd manager |
| Assist uninstall after failed timer/service stop | Both new cases returned success | `PYTHONPATH=src python -m pytest -q tests/component/test_install.py`: 55 passed | Actual microphone process and user systemd shutdown |
| Glance uninstall and retry | New timer/service Qt Test rows returned 0 instead of 1 | Full existing installer test binary: 28 Qt Test results passed, zero failures/skips | Full native rendering, installed service and packaging |
| Ambient uninstall and retry | New timer/service Qt Test rows returned 0 instead of 1 | Full existing installer test binary: 27 Qt Test results passed, zero failures/skips | Full native idle/rendering, installed service and packaging |
| Bridge active-client revocation | A revoked connection received a successful command result and an unsolicited state frame | Pairing module: 13 passed. Installed package plus MQTT extra, `python -m pytest -q tests/unit tests/component`: 905 passed | Hosted real-HA integration and supported deployment combinations |
| Flimmer fallback credentials and redirect credentials | Real HTTP challenges received credentials at another origin | New origin test plus all 14 CTest targets passed with the three Flimmer fixes applied together | Supported full application/Flatpak builds and deployment-specific authentication |
| Flimmer recorder build | QPointer instantiated a cast to incomplete QNetworkReply in generated meta-object code | Moving recording() to the implementation allowed all 13 original test targets to compile | Other supported compilers and Qt versions |
| Flimmer HTTP fixtures | Three existing auth scenarios failed across two targets on Qt 6.8.2; capitalized-only negative checks could miss lowercase headers | Proxy test alone: 18 passed. Combined Flimmer tree: all 14 targets passed, zero failures/skips | Hosted distro and architecture matrix |

The initial Bridge broad run had four environment failures: no curl, no MQTT extra, and no installed package metadata. Correcting the disposable environment, without changing those tests, produced the 905-test pass. These were not counted as product findings.

The native installer binaries were compiled directly from their existing Qt Test source and StubHome helpers in a temporary CMake harness linking Qt6::Core and Qt6::Test. The harness supplied GLANCE_SOURCE_DIR=/work or AMBIENT_SOURCE_DIR="/work" as required. The commands were `cmake -S /harness -B /tmp/build -DINSTALLER_TEST=/work/tests/component/<test source>`, `cmake --build /tmp/build -j4`, and `/tmp/build/installer`. This executes the real shell installer against fake releases and systemctl; it does not build or launch a real overlay.

For Flimmer the temporary harness compiled the repository's existing tests/CMakeLists.txt without pulling the app's KDE/QML runtime into the test build:

```cmake
cmake_minimum_required(VERSION 3.21)
project(velune_audit_tests LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_AUTOMOC ON)
find_package(Qt6 REQUIRED COMPONENTS Core Gui Network Sql Qml Test)
enable_testing()
set(PROJECT_SOURCE_DIR "${AUDIT_SOURCE_DIR}")
add_subdirectory("${AUDIT_SOURCE_DIR}/tests" tests)
```

Configure it with `cmake -S /harness -B /tmp/qt-build -DAUDIT_SOURCE_DIR=/tmp/combined`, then run `cmake --build /tmp/qt-build -j4` and `ctest --test-dir /tmp/qt-build --output-on-failure`. The combined source copy applied the origin fix, the recorder getter fix and the HTTP fixture fix; all 14 targets passed after the final redirect regression. No default branch was merged, test skipped, coverage gate lowered or production release created.

## Third-pass dependency, packaging and merged-code checks

Merged umbrella main at 6b98c9b passed 682 tests with 100% combined line coverage under Python 3.12.16 in an isolated Linux ARM64 container as an unprivileged user. The configured coverage threshold stayed unchanged. Stremio dependency PR #55 passed 83 unit and 472 browser/component tests and its hosted checks. VacuumTube packaging-CI PR #7 passed its real node-gyp header extraction and Electron build matrix on Linux and Windows; its macOS job never got a runner and the required report failed (R6-18 in [AUDIT_TRACKER.md](AUDIT_TRACKER.md)).

[DEPENDENCY_REVIEW.md](DEPENDENCY_REVIEW.md) records the rejected tar override and actual consumer failure. [HARDWARE_VALIDATION.md](HARDWARE_VALIDATION.md) separates virtual/stub evidence from pending physical tests. [LICENSE_REVIEW.md](LICENSE_REVIEW.md) records installed-notice checks and remaining distribution evidence.

## Live hardware evidence and repeated-suspend regression

[HARDWARE_VALIDATION.md](HARDWARE_VALIDATION.md) now records actual host GPU decode, D-Bus readiness, device ownership and inhibitor inspection. Remote #16 adds two tests that fail when resume recovery blocks the next suspend and inhibitor acquisition; all 901 tests pass after repair at unchanged 100% coverage. Interactive suspend/wake, media restoration, focus and microphone tests remain pending a suitable interruption window. No live installed source was replaced by this audit.

## Controlled live tests after owner authorization

Passive/fullscreen Glance state and hold cleanup, real Stremio pause/resume, overlapping interruption ownership, TV CEC standby/wake and local microphone open/close all produced the expected observations. Original paused playback and TV power on were restored. These results supersede the earlier lack of an interruption window. PC suspend remains pending a reliable wake path; physical focus, audible output, hotplug, lock, crash recovery and the second architecture remain open. [HARDWARE_VALIDATION.md](HARDWARE_VALIDATION.md) records the exact evidence boundaries.

## After the verification-round merges, 10 December 2026

| Item | Evidence | Remaining validation |
|---|---|---|
| Pinned TLS between the integration and the bridge (LRS-15, R6-02) | Real TLS handshakes against stand-in bridges on 127.0.0.1 in both repositories, and the bridge's integration suite against the integration's main and the pinning branch, in [bigscreen-bridge #34](https://github.com/Plasma-Bigscreen-Suite/bigscreen-bridge/pull/34) and [ha-bigscreen-bridge #26](https://github.com/Plasma-Bigscreen-Suite/ha-bigscreen-bridge/pull/26) | A real Home Assistant interface, the owner's television and a released bridge; the trust-on-first-use upgrade of an existing entry has run only against stand-ins |
| Couchside token binding dialog (R6-D4) | Real `Shell.qml` and controller, offscreen, with simulated key presses | A real television screen and remote, a real Music Assistant server and real mDNS |
| Remote installer test depends on the host (Low) | `tests/component/test_install.py::test_install_warns_when_the_app_cannot_run` fails on a machine that has /usr/bin/qml6 and passes in CI | Make the test independent of a qml6 installed on the host |

## Bigscreen UI adoption

The regression list for screens that adopt KDE's Bigscreen UI library, the offscreen picture comparison that guards their look, and the checks that need the live session and a real remote are in [BIGSCREEN_UI_TESTING.md](BIGSCREEN_UI_TESTING.md). The row "Profile, localization and accessibility" above is narrowed there for the two adopted screens (T40, H8). The library itself has no tests upstream. Gaps the first implementation pull requests left open (bigscreen-remote #24, plasma-bigscreen-suite #29, stremio-tv #59; drafts, not merged): held keys cannot be tested with Qt Quick Test, which cannot send auto-repeat events, so "a held OK or Back acts once" rests on reading the library's source until hardware check H4; pictures of pages reachable only by keys are not deterministic from run to run and prove nothing, so only start-up pages are proven unchanged; the `doctor` finding for a Qt mismatch was tested with fixtures, never on a real Qt upgrade; and whether the physical remote's held Back repeats and whether Qt WebEngine passes the mouse Back button to Stremio TV's page are unverified.
