# Bigscreen UI adoption: migration tracker

Status of every component named in [BIGSCREEN_UI_COMPONENT_MATRIX.md](BIGSCREEN_UI_COMPONENT_MATRIX.md), in the order of [BIGSCREEN_UI_MIGRATION_PLAN.md](BIGSCREEN_UI_MIGRATION_PLAN.md). Snapshot of 10 December 2026: the foundation phase (audit, decisions, documents) is done; no screen has been changed. The suite-wide audit tracker is [AUDIT_TRACKER.md](AUDIT_TRACKER.md); this continues its item LRS-12.

Library pin: `ef7d939b8de6485ae2a64a7bce21182cd7991df6` ([BIGSCREEN_UI_DEPENDENCIES.md](BIGSCREEN_UI_DEPENDENCIES.md)). Test and hardware check numbers (T1, H1 and so on) are from [BIGSCREEN_UI_TESTING.md](BIGSCREEN_UI_TESTING.md). Owner decisions (D1 to D7) are in the plan.

Status values: **Not started**, **In progress**, **In review** (draft pull request open), **Awaiting human validation** (automated tests pass, hardware checks pending), **Done**, **Retained** (decided not to migrate; reason in the matrix), **Deferred** (waits for a decision), **Blocked**.

Update rule: the pull request that changes a row's state edits this file in a follow-up to this repository, with the pull request link and the actual test counts. "Test results" never says "passed" without a count and where it ran.

## Foundation

| Repository | Existing custom component | Selected upstream equivalent | Migration status | PR link | Test results | Dependency requirements | Removed custom code | Remaining blockers | Human validation requirements |
|---|---|---|---|---|---|---|---|---|---|
| plasma-bigscreen-suite | (none) Audit, matrix, plan, dependency strategy, test plan | n/a | In review | this pull request | Documents only. Library build and import proof on the test television, offscreen: run 1 on Qt 6.11.1, 5 of 5 Qt Quick Test results; run 2 on Qt 6.12.0 and KDE Frameworks 6.32.0 (the tested set), 5 of 5 and 14 of 14 pattern results, against the system install and the private prefix | n/a | n/a | Owner decisions D2, D4, D5, D6 | Owner reads the plan and answers the open decisions |
| plasma-bigscreen-suite | (none) Central pin, `doctor` finding, install notice, contract section | n/a | Not started | | | Standard library only (repository rule) | n/a | D1 | None |

## bigscreen-remote (step 1, reference)

| Repository | Existing custom component | Selected upstream equivalent | Migration status | PR link | Test results | Dependency requirements | Removed custom code | Remaining blockers | Human validation requirements |
|---|---|---|---|---|---|---|---|---|---|
| bigscreen-remote | `Main.qml` page stack (`QQC2.StackView` with own transitions) | `StackView`, transitions set to today's | Not started | | | Module at the pin; Qt 6.11; Kirigami, KColorScheme at run time | None (type swap) | Step 0; D5, D6 | H2, H3, H6 |
| bigscreen-remote | `Main.qml` `goBack()` on Escape and Back; `Page.qml` `Keys.onPressed` | `BackHandler` (the stack's own, plus one that quits at depth 1) | Not started | | | as above | `Page.qml` key block; the quit branch of `goBack()` | as above | H2, H3, H5 |
| bigscreen-remote | `MenuPage.qml` row delegate (plain item with key handlers) | `ButtonDelegate` with today's `background` and `contentItem` | Not started | | | as above | Return, Enter, Space handlers; pointer handling duplicated by the base type | as above | H1, H4, H5, H6 |
| bigscreen-remote | `TextPage.qml` "Save" (`QQC2.Button` with key handlers) | `Button` with today's `background` and `contentItem` | Not started | | | as above | Return and Enter handlers | as above | H1, H9 |
| bigscreen-remote | `Main.qml` as the only entry file | Loader with a "module missing" page (no upstream type) | Not started | | | QtQuick only | n/a (added) | as above | H7 |
| bigscreen-remote | `MenuPage.qml` `ListView`; confirmation and choice pages; `TextPage.qml` `QQC2.TextField`; `Page.qml` frame; capture and about pages; `Backend.qml` | `ListView`, `Dialog`, `ComboBoxDelegate`, `TextField`, `Page` considered | Retained | n/a | n/a | n/a | n/a | n/a | None |
| bigscreen-remote | `scripts/test-ui.sh`, `tests/qml/tst_textpage.qml`, CI job `ui` | n/a | Not started | | Today: 8 Qt Quick Test results in CI | Module on the import path in CI | n/a | Step 0 | None |

## bigscreen-bridge (step 2)

| Repository | Existing custom component | Selected upstream equivalent | Migration status | PR link | Test results | Dependency requirements | Removed custom code | Remaining blockers | Human validation requirements |
|---|---|---|---|---|---|---|---|---|---|
| bigscreen-bridge | `components/Card.qml` background from the private `org.kde.bigscreen` module | `DelegateBackground` from `org.kde.bigscreen.ui` | Not started | | | Module at the pin instead of `plasma-bigscreen`'s private module | The private import (no suite code) | Step 1 validated | H6 |
| bigscreen-bridge | `main.qml` Escape, Back, Backspace handling | `BackHandler` on the page scope; Backspace stays local | Not started | | | as above | Escape and Back cases of the key handler | as above | H2, H5 |
| bigscreen-bridge | `components/UpdateSection.qml` Back while asking | `BackHandler` enabled while the question is open | Not started | | | as above | Escape and Back cases | as above | H2 |
| bigscreen-bridge | `main.qml` as the only entry file | Loader with a "module missing" page | Not started | | | QtQuick only | n/a (added) | as above | H7 |
| bigscreen-bridge | `QQC2.Label` in 12 files | `Label` | Deferred | | | | | Low value; revisit after step 2 | H6 if done |
| bigscreen-bridge | Card OK handling; update pills; `QQC2.ApplicationWindow`; `ListView`; `Pill`, `Tile`, `Bar`; sections; `Ui.qml`; `LiveSource.qml` | `EnterKeyHandler`, `Button` with `KeyNavigationGroup`, `ApplicationWindow`, `ListView`, `Badge`, `ProgressBar`, `Units` considered | Retained | n/a | n/a | n/a | n/a | n/a | None |
| bigscreen-bridge | `bigscreen-status/tests/` (six files), `tests/run.sh`, `tests/Dockerfile` | n/a | Not started | | Not run in this phase | Module on the import path | n/a | Step 1 validated | None |

## couchside (step 4)

| Repository | Existing custom component | Selected upstream equivalent | Migration status | PR link | Test results | Dependency requirements | Removed custom code | Remaining blockers | Human validation requirements |
|---|---|---|---|---|---|---|---|---|---|
| couchside | `Toast.qml` (no role for assistive technology) | Convention of `Toast` (alert role); no import | Not started (optional) | | | None | None | None | H8 |
| couchside | `Shell.qml` Back as a window `Shortcut` (mouse Back not handled) | Convention of `BackHandler` (mouse Back); no import | Not started (optional) | | | None | None | A look at what the real air-mouse sends | H5 |
| couchside | `Main.qml` Back wiring | `BackHandler` in `Main.qml` only (pilot approved by the owner); `Shell.qml` stays free of Kirigami and the library | Not started (approved) | | Library built in `org.kde.Sdk//6.11` and loaded under the Flatpak's PySide6 6.11.3; `BackHandler` fired for Escape and Back there (evaluation, offscreen) | Library as a module in the Flatpak manifest at the suite's pin, with LGPL text and source pointer; a `/usr` install on the host does not reach the Flatpak. Test wheel pinned to the shipped Qt minor (6.11.x; today `>=6.8` resolves to 6.12.1): the coordinator's reading of the owner's answer "This is update", to be confirmed in the pull request | None expected | Steps 1 and 2 validated; confirmation of the wheel pin | H2 in the installed Flatpak |
| couchside | `FocusButton`, `PillButton`, `Chip`, `ListRow`, `MediaCardItem`, `SetupPage` | `RoundButton`, `Button`, `Chip`, `ButtonDelegate`, `MediaCard`, `ScrollablePage` with delegates | Deferred | | | A PySide6 and module pair built from one Qt, in tests as well as in the Flatpak | | Wheel-based tests cannot load the module; revisit if the test set-up changes | H1 to H6 |
| couchside | `ActionSheet`, `TvTextField`, `FocusRing`, `GradientFill`, `Theme`, `Icon`, `TopBar`, the pages, overlays, Now Playing, visualizer, QR | `Dialog`, `TextField`, `DelegateBackground`, `Units`, `NavigationBar`, `PlayerOverlay` and others considered | Retained | n/a | n/a | n/a | n/a | n/a | None |

## plasma-glance, plasma-ambient, plasma-assist (step 5)

| Repository | Existing custom component | Selected upstream equivalent | Migration status | PR link | Test results | Dependency requirements | Removed custom code | Remaining blockers | Human validation requirements |
|---|---|---|---|---|---|---|---|---|---|
| plasma-assist | `overlay/qml/Settings.qml` and `SettingsModel::key()` | `ScrollablePage`, `ButtonDelegate`, `SwitchDelegate`, `ComboBoxDelegate`, `Dialog`, `BackHandler`, `KeyNavigationGroup` | Deferred | | | Would raise Qt 6.4 to 6.11 and add Kirigami, KColorScheme | Would move key routing out of 1,195 lines of C++ | D2 (recommendation: no) | H1 to H9 |
| plasma-glance | `qml/Settings.qml` and `SettingsController::key()` | as above | Deferred | | | Would raise Qt 6.8 to 6.11 and end "no KDE Frameworks" | Would move key routing out of 913 lines of C++ | D2 | H1 to H9 |
| plasma-ambient | `qml/Settings.qml` and `SettingsController::key()` | as above | Deferred | | | as Glance; releases are built with a Qt 6.8.3 SDK | Would move key routing out of 1,724 lines of C++ | D2 | H1 to H9 |
| plasma-glance | Passive cards, quick menu, camera, picture, video and web views (14 files) | `Toast`, `BusyIndicator`, `PlaceholderMessage`, `ContextDrawer` considered | Retained | n/a | n/a | n/a | n/a | n/a | None |
| plasma-ambient | Screensaver layers, clock, credits, scene preview (7 files) | `BackdropImage`, `AmbientBackground` considered | Retained | n/a | n/a | n/a | n/a | n/a | None |
| plasma-assist | Voice overlay (7 files) | none | Retained | n/a | n/a | n/a | n/a | n/a | None |

## Other repositories

| Repository | Existing custom component | Selected upstream equivalent | Migration status | PR link | Test results | Dependency requirements | Removed custom code | Remaining blockers | Human validation requirements |
|---|---|---|---|---|---|---|---|---|---|
| stremio-tv | `ui/js/nav.js` Back handling: each auto-repeat of a held Back is a new press; the mouse Back button is ignored | Conventions of `BackHandler` only (held Back acts once; mouse Back goes back). No library, no QML | In progress | branch `ui/back-key-conventions`; draft pull request to follow | Not yet reported | None | None | None; tests in `test/component/ui.test.js` in the same change (100% gate) | H2, H4, H5 in the real player |
| stremio-tv | Quit question "Exit Stremio TV?" | Upstream `QuitDialog` wording "Quit ...?" | Retained (owner's decision: keep the wording) | n/a | n/a | n/a | n/a | n/a | None |
| stremio-tv | The web interface as a whole | none (a QML library cannot be used from a web page) | Retained | n/a | n/a | n/a | n/a | n/a | None |
| VacuumTube | No interface of its own in the fork | none; nothing to migrate | Retained | n/a | n/a | n/a | n/a | n/a | None |
| filmmer | Already uses the library at `b5ad9c0` from the old URL | Align with the suite's pin | Deferred | | | | | D4; belongs upstream first | Its own interface re-test |
| bigscreen-homeassistant | No Qt interface | n/a | Retained | n/a | n/a | n/a | n/a | n/a | None |

## Open items that are not components

| Item | Owner | State |
|---|---|---|
| Decisions | Owner | D1 done; D3 approved (wheel pin to be confirmed); D7 decided (keep "Exit Stremio TV?"); D2, D4, D5, D6 open |
| System-wide install of the pinned library on the test television | Owner (needs root) | Done 10 December 2026 against Qt 6.12.0; to be redone after each Qt update until neon packages the library |
| ARM64 build and run | Whoever has the board | Not run |
| Whether a plugin built on one Qt minor loads on the next without a rebuild | Foundation, run 2 | Observed once (6.11.1 build under 6.12.0: loads, 5 of 5). The rule stays: rebuild when Qt changes |
| Upstream proposals | Owner decides what, if anything, is sent | Listed in [BIGSCREEN_UI_UPSTREAM_OPPORTUNITIES.md](BIGSCREEN_UI_UPSTREAM_OPPORTUNITIES.md); nothing sent |
