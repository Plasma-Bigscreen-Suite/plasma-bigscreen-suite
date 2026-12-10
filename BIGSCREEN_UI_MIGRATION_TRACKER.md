# Bigscreen UI adoption: migration tracker

Status of every component named in [BIGSCREEN_UI_COMPONENT_MATRIX.md](BIGSCREEN_UI_COMPONENT_MATRIX.md), in the order of [BIGSCREEN_UI_MIGRATION_PLAN.md](BIGSCREEN_UI_MIGRATION_PLAN.md). The suite-wide audit tracker is [AUDIT_TRACKER.md](AUDIT_TRACKER.md); this continues its item LRS-12.

**Snapshot of 10 December 2026.** Three implementation pull requests are open as drafts: step 0 (the suite's pin and warnings), step 1 (Remote Settings, the reference migration) and step 3 (Stremio TV's Back conventions). **None is merged, none has been reviewed by the owner, and no hardware check has been done.** Step 2 (Bridge Status) and step 4 (the Couchside pilot) are in progress with no pull request yet. No released component has changed: on every television the screens, `doctor` and `install` behave as before.

Library pin: `ef7d939b8de6485ae2a64a7bce21182cd7991df6` ([BIGSCREEN_UI_DEPENDENCIES.md](BIGSCREEN_UI_DEPENDENCIES.md)). Test and hardware check numbers (T1, H1 and so on) are from [BIGSCREEN_UI_TESTING.md](BIGSCREEN_UI_TESTING.md). Owner decisions (D1 to D7) are in the plan.

How to read the results here: test counts are those each pull request's author ran and reported in its description, with where they ran. They were not re-run for this tracker. CI states were read from GitHub on 10 December 2026 for the head commit named. "Offscreen" always means no display, a private home and a private bus; it never means the live session.

Status values: **Not started**; **In progress** (work begun, no pull request); **Draft PR open, not merged, awaiting owner review**; **Awaiting human validation** (reviewed, automated tests pass, hardware checks pending); **Merged and validated** (no row has this); **Retained** (decided not to migrate; reason in the matrix); **Deferred** (waits for a decision); **Blocked**.

Update rule: this file is updated centrally, in the pull request that carries these documents (plasma-bigscreen-suite #28), from the descriptions of the implementation pull requests. Component repositories do not open documentation pull requests for it. "Test results" never says "passed" without a count and where it ran.

## Pull requests

| Step | Repository | Pull request | Branch | Head read | Status | CI on that head |
|---|---|---|---|---|---|---|
| Foundation | plasma-bigscreen-suite | [#28](https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/pull/28) | `docs/bigscreen-ui-migration` | this branch | Draft PR open, not merged, awaiting owner review | see the pull request |
| 0 | plasma-bigscreen-suite | [#29](https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/pull/29) | `build/package-bigscreen-ui` | `61cd5b7` | Draft PR open, not merged, awaiting owner review | All checks green: lint, unit, component, integration, cross, package, dependency review, CodeQL |
| 1 | bigscreen-remote | [#24](https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote/pull/24) | `ui/adopt-bigscreen-ui-settings` | `f0d7059` | Draft PR open, not merged, awaiting owner review | All checks green: `ci` lint, unit, component; `ui` component and integration (Fedora 45); dependency review; CodeQL |
| 2 | bigscreen-bridge | none yet | `ui/adopt-bigscreen-ui-status` | | In progress | |
| 3 | stremio-tv | [#59](https://github.com/Plasma-Bigscreen-Suite/stremio-tv/pull/59) | `ui/back-key-conventions` | `ea481f6` | Draft PR open, not merged, awaiting owner review | All checks green: lint, unit, component, integration, package, dependency review, CodeQL |
| 4 | couchside | none yet | `ui/adopt-bigscreen-ui-back` | | In progress | |

The plan's order said step 2 waits for step 1 to be merged and validated, and step 4 for steps 1 and 2. Work on steps 2 and 4 has started before that, which departs from the plan as first written. The plan now states the condition as one on merging: nothing from step 2 or 4 is merged before step 1 has been reviewed and its hardware checks recorded. Until then they stay drafts, and what step 1's review changes is carried into them.

#29 is cut from `main`, not from #28, and the two do not touch the same files. #24 does not need #29 to work; without #29 the suite's `doctor` and `install` simply say nothing about the library.

## Foundation and step 0: plasma-bigscreen-suite

| Repository | Existing custom component | Selected upstream equivalent | Migration status | PR link | Test results | Dependency requirements | Removed custom code | Remaining blockers | Human validation requirements |
|---|---|---|---|---|---|---|---|---|---|
| plasma-bigscreen-suite | (none) Audit, matrix, plan, dependency strategy, test plan | n/a | Draft PR open, not merged, awaiting owner review | #28 | Documents only. Library build and import proof on the test television, offscreen: run 1 on Qt 6.11.1, 5 of 5 Qt Quick Test results; run 2 on Qt 6.12.0 and KDE Frameworks 6.32.0 (the tested set), 5 of 5 and 14 of 14 pattern results, against the system install and the private prefix | n/a | n/a | Owner decisions D2, D4, D5, D6 | Owner reads the plan and answers the open decisions |
| plasma-bigscreen-suite | (none) Central pin in `versions.toml`; detection (`bigscreen_ui.py`); `doctor` findings; `install` notice; `uninstall` keeps the private prefix; contracts section 13; `docs/install.md` section | n/a | Draft PR open, not merged, awaiting owner review | #29 | Reported in #29, on the test television (KDE neon 24.04, Python 3.12.3), private home and buses: `ruff check` and `ruff format --check` clean (125 files); `pytest --cov`: 723 passed in 196.72 s, 4,286 statements, 0 missed, 100%. New: 16 component tests in `tests/component/test_suite_bigscreen_ui.py` and unit tests for the reader (13 invalid-table cases among them). Read-only detection against the television's real `/usr`, `qtpaths6` and `libQt6Core` with a fake Remote release in a private home: found the system install, version 0.1.0, built for 6.12, "No problems found"; with the private prefix linked in, that copy is found first. The Qt-mismatch finding was exercised with fixtures only | The installer stays standard library only. It may run `qtpaths6 --query QT_INSTALL_QML` (read only), and only when an installed screen imports the module | None: additive (17 files, 914 lines added, 21 removed) | Owner review. Contracts section 13 and the comment in `versions.toml` say a component repository "never carries a pin of its own"; Remote's CI script does name the commit, so that wording needs the "copy of the pin" rule below before merge. Not verified: ARM64; a distribution that packages the library; a real Qt upgrade on a television; a patch-level Qt change for a copy without `BUILD-INFO` (the `/usr` install has none). A missing `kde-qmlmodule.version` is not reported. Package names in the printed commands are KDE neon's | None of its own. H10 exercises it: after a Qt update, `doctor` should name the rebuild |

## Step 1: bigscreen-remote (reference)

All rows: draft PR open, not merged, awaiting owner review; bigscreen-remote #24. The results, requirements and hardware checks common to all rows are in the sections after the table.

| Repository | Existing custom component | Selected upstream equivalent | Migration status | PR link | Test results | Dependency requirements | Removed custom code | Remaining blockers | Human validation requirements |
|---|---|---|---|---|---|---|---|---|---|
| bigscreen-remote | `Main.qml` page stack (`QQC2.StackView` with own transitions) | `StackView`, six transitions set to today's (140 ms fade in on push, pop and replace; exits `null`), now in the new `App.qml` | Draft PR open, not merged, awaiting owner review | #24 | `tst_navigation.qml`, part of the 46 results below: push, pop, Back ignored during the fade, the fade is today's | Module at the pin; Qt 6.11; Kirigami, KColorScheme at run time | None (type swap) | D5, D6; owner review | H2, H3, H6 |
| bigscreen-remote | `Main.qml` `goBack()` on Escape and Back; `Page.qml` `Keys.onPressed` | `BackHandler` (the stack's own, plus one on `App.qml`'s scope that quits at depth 1). `goBack()` stays for pages that leave by themselves | Draft PR open, not merged, awaiting owner review | #24 | T5, T6, T7, T8, T9, T10 pass (in the 46). Held Back (T4): not run | as above | `Page.qml`'s Escape and Back block | as above | H2, H3, H4, H5 |
| bigscreen-remote | `MenuPage.qml` row delegate (plain item with key handlers and a `MouseArea`) | `ButtonDelegate` with today's card as `background` and today's content as `contentItem`; `containmentMask: background`; caption height as top inset and top padding; disabled rows still focusable, half opacity on both items | Draft PR open, not merged, awaiting owner review | #24 | `tst_menupage.qml`, in the 46: T1, T2, T3 (Return, Enter, Select, Space once each), T12, OK on release, disabled row, row geometry, T40. Held OK (T4): not run | as above | Return, Enter and Space handlers; the `MouseArea` | as above, and **Select on rows is new behaviour, flagged for sign-off (D6)** | H1, H4, H5, H6, H8 |
| bigscreen-remote | `TextPage.qml` "Save" (`QQC2.Button` with key handlers) | `Button` with today's `background` and `contentItem`, paddings 6/6/8/8 (Qt Basic's) | Draft PR open, not merged, awaiting owner review | #24 | `tst_textpage.qml`: 9 results (8 before; "Save acts on release" added), in the 46 | as above | Return, Enter and Select handlers | as above | H1, H9 |
| bigscreen-remote | `Main.qml` as the only entry file | Loader with a "cannot open" message page (no upstream type), `--self-test` | Draft PR open, not merged, awaiting owner review | #24 | `tests/qml-missing`: 9 passed; self-test exits 0 with the module and 1 without | Qt Quick only for the entry file, **and `org.kde.plasma.workspace.dbus`**, because `Backend` stays in `Main.qml`: without that module the window still fails entirely, as before, and no message page is shown | n/a (added, about 60 lines) | as above | H7 |
| bigscreen-remote | Launcher (`settings_app.py`, `cli.py`), `install.sh` | n/a | Draft PR open, not merged, awaiting owner review | #24 | Python tests in the repository's own suite (see below) | Private prefix put first on `QML_IMPORT_PATH` when it holds the module; `install.sh` warns without failing | n/a | as above | None |
| bigscreen-remote | `MenuPage.qml` `ListView`; confirmation and choice pages; `TextPage.qml` `QQC2.TextField`; `Page.qml` frame; capture and about pages; `Backend.qml` | `ListView`, `Dialog`, `ComboBoxDelegate`, `TextField`, `Page` considered | Retained | n/a | n/a | n/a | n/a | n/a | None. The capture page got no `BackHandler`: the daemon's router takes the remote's next key, so Back never reaches Qt there |
| bigscreen-remote | `scripts/test-ui.sh`, `tests/qml/`, CI job `ui` | n/a | Draft PR open, not merged, awaiting owner review | #24 | See below | CI container `fedora:45` by digest (Qt 6.11.2, KDE Frameworks 6.30); `ubuntu:24.04` has Qt 6.4 and cannot run the tests. `scripts/ci-ui-setup.sh` builds the library at the pin on every run and installs `plasma-workspace` and `python3-dbus-next` | n/a | The script holds a copy of the pin (below) | None |

### Step 1: recorded results

As reported in #24. On the test television: KDE neon 24.04, `qml6 --version` Qml Runtime 6.12.0, KDE Frameworks 6.32.0, offscreen, software backend, private home, `dbus-run-session`, `nice`; library from the system install in `/usr` (0.1.0, `ef7d939`), `QML_IMPORT_PATH` unset.

| Command | Result |
|---|---|
| `sh scripts/test-ui.sh` | `tests/qml`: 46 passed, 0 failed, 0 skipped. `tests/qml-missing`: 9 passed, 0 failed, 0 skipped. Self-test: 0 with the library, 1 without |
| The same with `QML_IMPORT_PATH` at the private build | 46/0/0, 9/0/0, self-test 0 and 1 |
| `sh scripts/test-ui-integration.sh` (keys, real `Backend.qml`, D-Bus, real settings service on a private bus, then the saved file) | 5 passed, 0 failed, 0 skipped; saved-file check passed (the three changes are in it, everything else kept, `config.toml.bak` is the original) |
| `python -m pytest --cov` | 1,088 passed, 1 failed, coverage 100%. The failure, `test_install_warns_when_the_app_cannot_run`, fails the same way on the base commit `0f8da7b` on that machine: it assumes there is no `/usr/bin/qml6`. It passes in CI |
| `ruff check . && ruff format --check .` | Clean; 91 files |
| The new QML tests against the base commit's `ui/` | 8 fail there, as intended: Select on a row, OK on release (rows and Save), accessible names, the caption click, row geometry and opacity, no `App.qml` |
| CI, head `f0d7059` | `ci / component` 301 passed; `ui / component` on Fedora 45, Qt 6.11.2, library built at the pin: 46 passed, 9 passed, self-test 0 and 1; `ui / integration`: 5 passed and the saved-file check |

Not run, with the reason given in #24: T4 (held OK or Back: Qt Quick Test cannot send auto-repeat events; read from the library's source only); T34 (GPU backend: offscreen is always the software backend); T35 (long labels, right to left).

Pictures:

- The 13 pages `--page` reaches, before and after, at 1280x720, 1920x1080 and 3840x2160: **39 of 39 identical**, per pixel (`scripts/ui-shots.sh`).
- 22 pictures of pages reached only by keys (confirmation, choice, text, app picker, highlight on first, middle and last row): **not proven identical.** The scratch harness that takes them is not deterministic from run to run in either version: on some runs a page is 1 to 2 brightness levels darker over the page frame, the base commit included, with the same pixel counts. Over four runs per version each page's usual rendering was byte-identical between base and branch. They are left to the comparison on the panel (H6).
- No (c) item: no unintended visible difference was found.

Size: Remote's UI QML grew by 90 lines. #24 gives 1,192 to 1,282 for the files it touched; counting the untouched `Backend.qml` (91 lines) as the matrix does, 1,283 to 1,373 (counted with `git show <commit>:ui/*.qml | wc -l` at `0f8da7b` and `f0d7059`). About 24 lines of custom key and pointer handling were removed; the loader, message page and self-test add about 60, the delegate's geometry about 20, and 13 lines pass the window's values on to `app`. The migration buys a shared convention, not fewer lines.

### Step 1: human validation (H1 to H10), all pending

None has been done. They need the live session, the real remotes, CEC and the on-screen keyboard. #24 claims nothing about the television.

| # | For Remote Settings |
|---|---|
| H1 | OK once per press with the CEC remote and the air remote; whether the live platform theme's button keys make Select or Space act twice, or make other keys act on a row |
| H2 | Back from three levels deep, one press at a time, then close from the first page |
| H3 | Fast Back during a page change, and Back straight after a save (it is ignored during the fade back) |
| H4 | Held Down through a list, held OK, held Back: one action each. This is the only evidence there will be for held keys |
| H5 | Air-mouse click on a row; the mouse Back button; and on "Add a button", whether the mouse Back button leaves the page (it does if the daemon does not capture the air remote's mouse buttons) |
| H6 | Look on the panel, including the 22 key-driven pages that the pictures did not prove |
| H7 | The message page, readable from the sofa (by pointing the screen at an empty import path, never by removing files from `/usr`) |
| H8 | Orca reads the row titles |
| H9 | The on-screen keyboard on the text pages |
| H10 | After a Qt update: the screen opens, or shows the message page and `doctor` names the rebuild |

## Step 2: bigscreen-bridge

In progress on branch `ui/adopt-bigscreen-ui-status`; no pull request yet, no results. The rows are the plan.

| Repository | Existing custom component | Selected upstream equivalent | Migration status | PR link | Test results | Dependency requirements | Removed custom code | Remaining blockers | Human validation requirements |
|---|---|---|---|---|---|---|---|---|---|
| bigscreen-bridge | `components/Card.qml` background from the private `org.kde.bigscreen` module | `DelegateBackground` from `org.kde.bigscreen.ui` | In progress | | | Module at the pin instead of `plasma-bigscreen`'s private module | The private import (no suite code) | Owner review of step 1 before merge | H6 |
| bigscreen-bridge | `main.qml` Escape, Back, Backspace handling | `BackHandler` on the page scope; Backspace stays local | In progress | | | as above | Escape and Back cases of the key handler | as above | H2, H4, H5 |
| bigscreen-bridge | `components/UpdateSection.qml` Back while asking | `BackHandler` enabled while the question is open | In progress | | | as above | Escape and Back cases | as above | H2 |
| bigscreen-bridge | `main.qml` as the only entry file (a `QQC2.ApplicationWindow` that imports Kirigami) | Loader with a "cannot open" message page | In progress | | | To be settled in the pull request: an entry file that imports Kirigami cannot show the message when Kirigami is the missing part | n/a (added) | That design point | H7 |
| bigscreen-bridge | `QQC2.Label` in 12 files | `Label` | Deferred | | | | | Low value; revisit after step 2 | H6 if done |
| bigscreen-bridge | Card OK handling; update pills; `ListView`; `Pill`, `Tile`, `Bar`; sections; `Ui.qml`; `LiveSource.qml` | `EnterKeyHandler`, `Button` with `KeyNavigationGroup`, `ListView`, `Badge`, `ProgressBar`, `Units` considered | Retained | n/a | n/a | n/a | n/a | n/a | None |
| bigscreen-bridge | `bigscreen-status/tests/` (six files), `tests/run.sh`, `tests/Dockerfile` | n/a | In progress | | Not run in this phase | Module in the test image, built at the pin (a copy of the pin); the image's Qt must be 6.11 or newer, not yet checked | n/a | Held-Back tests cannot be written in Qt Quick Test | None |

## Step 3: stremio-tv, and the other repositories without QML to migrate

| Repository | Existing custom component | Selected upstream equivalent | Migration status | PR link | Test results | Dependency requirements | Removed custom code | Remaining blockers | Human validation requirements |
|---|---|---|---|---|---|---|---|---|---|
| stremio-tv | Back handling: each auto-repeat of a held Back was a new press (`ui/js/nav.js`; in `ui/js/player.js` a held Back hid the controls and then closed the player); the mouse Back button was ignored | Conventions of `BackHandler` only. No library, no QML. `nav.js` returns on `e.repeat` in its Back branch; `player.js`'s existing repeat check is widened to Back; `mouseup` with button 3 is routed through the same `onKeyDown` path as the key, so the player, trailer and modals handle it. `ui/js/profiles.js` needed no change (it hands Back on to `Nav`) | Draft PR open, not merged, awaiting owner review | stremio-tv #59 | Reported in #59, on a KDE neon 24.04 build host (headless Chromium, private home, `dbus-run-session`): `npm run lint` exit 0; unit 83 of 83; component 479 of 479 (`ui.test.js` alone 185 of 185). Component-level line coverage: `nav.js` 100%, `player.js` 99.1% (lines 376 to 381, untouched by the change), `profiles.js` 100%. Integration level not run locally (needs the dev container); it and the combined 100% gate ran in CI, green on `ea481f6`. Tests were written first and seen to fail | None | None (3 files, 43 lines added, 3 removed) | Owner review | S1 and S2 below; H2, H4, H5 in the real player |
| stremio-tv | Quit question "Exit Stremio TV?" | Upstream `QuitDialog` wording "Quit ...?" | Retained (owner's decision: keep the wording) | n/a | n/a | n/a | n/a | n/a | None |
| stremio-tv | The web interface as a whole | none (a QML library cannot be used from a web page) | Retained | n/a | n/a | n/a | n/a | n/a | None |
| VacuumTube | No interface of its own in the fork | none; nothing to migrate | Retained | n/a | n/a | n/a | n/a | n/a | None |
| filmmer | Already uses the library at `b5ad9c0` from the old URL | Align with the suite's pin | Deferred | | | | | D4; belongs upstream first | Its own interface re-test |
| bigscreen-homeassistant | No Qt interface | n/a | Retained | n/a | n/a | n/a | n/a | n/a | None |

### Step 3: human validation, both pending

| # | Check | Why it cannot be automated |
|---|---|---|
| S1 | Hold the physical remote's Back on a detail page and in the player: one screen back, no exit prompt; in the player the controls hide and the player stays | Whether the remote's held Back arrives as key-down events with `repeat` set is a property of the remote and the input stack. If some remote set `repeat` on every press, Back would be ignored; OK already relies on the same assumption |
| S2 | Press the air-mouse's Back button in the interface, the player and a modal | Whether Qt WebEngine delivers mouse button 3 to the page as `mouseup` with `button === 3`, and whether anything in Chromium or Qt still navigates on it, was not verified. If the view takes the button first, the new listener never runs and the old behaviour remains |

## Step 4: couchside

In progress on branch `ui/adopt-bigscreen-ui-back`; no pull request yet, no results.

| Repository | Existing custom component | Selected upstream equivalent | Migration status | PR link | Test results | Dependency requirements | Removed custom code | Remaining blockers | Human validation requirements |
|---|---|---|---|---|---|---|---|---|---|
| couchside | `Main.qml` Back wiring | `BackHandler` in `Main.qml` only (pilot approved by the owner); `Shell.qml` stays free of Kirigami and the library | In progress | | From the evaluation only, offscreen: library built in `org.kde.Sdk//6.11` and loaded under the Flatpak's PySide6 6.11.3; `BackHandler` fired for Escape and Back there | Library as a module in the Flatpak manifest at the suite's pin (a copy of the pin), with LGPL text and source pointer; a `/usr` install on the host does not reach the Flatpak, and the suite's `doctor` does not look at applications. Test wheel pinned to the shipped Qt minor (6.11.x; today `>=6.8` resolves to 6.12.1): a reading of the owner's answer "This is update", to be confirmed | None expected | Confirmation of the wheel pin reading; owner review of step 1 before merge | H2 and H4 in the installed Flatpak; H5 (mouse Back starts to work) |
| couchside | `Toast.qml` (no role for assistive technology) | Convention of `Toast` (alert role); no import | Not started (optional) | | | None | None | None | H8 |
| couchside | `Shell.qml` Back as a window `Shortcut` (mouse Back not handled) | Convention of `BackHandler` (mouse Back); no import | Not started (optional) | | | None | None | A look at what the real air-mouse sends | H5 |
| couchside | `FocusButton`, `PillButton`, `Chip`, `ListRow`, `MediaCardItem`, `SetupPage` | `RoundButton`, `Button`, `Chip`, `ButtonDelegate`, `MediaCard`, `ScrollablePage` with delegates | Deferred | | | A PySide6 and module pair built from one Qt, in tests as well as in the Flatpak | | Wheel-based tests cannot load the module; revisit if the test set-up changes | H1 to H6 |
| couchside | `ActionSheet`, `TvTextField`, `FocusRing`, `GradientFill`, `Theme`, `Icon`, `TopBar`, the pages, overlays, Now Playing, visualizer, QR | `Dialog`, `TextField`, `DelegateBackground`, `Units`, `NavigationBar`, `PlayerOverlay` and others considered | Retained | n/a | n/a | n/a | n/a | n/a | None |

## Step 5: plasma-glance, plasma-ambient, plasma-assist

| Repository | Existing custom component | Selected upstream equivalent | Migration status | PR link | Test results | Dependency requirements | Removed custom code | Remaining blockers | Human validation requirements |
|---|---|---|---|---|---|---|---|---|---|
| plasma-assist | `overlay/qml/Settings.qml` and `SettingsModel::key()` | `ScrollablePage`, `ButtonDelegate`, `SwitchDelegate`, `ComboBoxDelegate`, `Dialog`, `BackHandler`, `KeyNavigationGroup` | Deferred | | | Would raise Qt 6.4 to 6.11 and add Kirigami, KColorScheme | Would move key routing out of 1,195 lines of C++ | D2 (recommendation: no) | H1 to H9 |
| plasma-glance | `qml/Settings.qml` and `SettingsController::key()` | as above | Deferred | | | Would raise Qt 6.8 to 6.11 and end "no KDE Frameworks" | Would move key routing out of 913 lines of C++ | D2 | H1 to H9 |
| plasma-ambient | `qml/Settings.qml` and `SettingsController::key()` | as above | Deferred | | | as Glance; releases are built with a Qt 6.8.3 SDK | Would move key routing out of 1,724 lines of C++ | D2 | H1 to H9 |
| plasma-glance | Passive cards, quick menu, camera, picture, video and web views (14 files) | `Toast`, `BusyIndicator`, `PlaceholderMessage`, `ContextDrawer` considered | Retained | n/a | n/a | n/a | n/a | n/a | None |
| plasma-ambient | Screensaver layers, clock, credits, scene preview (7 files) | `BackdropImage`, `AmbientBackground` considered | Retained | n/a | n/a | n/a | n/a | n/a | None |
| plasma-assist | Voice overlay (7 files) | none | Retained | n/a | n/a | n/a | n/a | n/a | None |

## Copies of the pin

`versions.toml` (`[libraries.bigscreen-ui]`, added by #29) is the suite's one pin. Nothing a television runs names a commit. A repository whose CI must build the library, or whose Flatpak bundles it, holds a copy of the commit; a copy must equal the pin. No automated check compares them today: the pull request that moves the pin changes every row of this table in the same round. See [BIGSCREEN_UI_DEPENDENCIES.md](BIGSCREEN_UI_DEPENDENCIES.md), "The pin".

| Repository | Where | State |
|---|---|---|
| plasma-bigscreen-suite | `versions.toml`, `[libraries.bigscreen-ui]` (the pin itself); `docs/install.md` repeats the commit in its commands | In #29, not merged |
| bigscreen-remote | `scripts/ci-ui-setup.sh` (`commit=`); the README names the short form `ef7d939` | In #24, not merged |
| bigscreen-bridge | The test image, expected | In progress |
| couchside | The Flatpak manifest, expected | In progress |
| filmmer | Submodule at `b5ad9c0` from the old URL: a different commit, the one known exception | D4 |

## Open owner decisions

| | Decision | State |
|---|---|---|
| D2 | Re-architect the Glance, Ambient and Assist settings windows so they could use the library | Open. Recommendation: no |
| D4 | Flimmer's submodule: ask its upstream to move to the official URL and the suite's pin, or carry that in the fork | Open. Recommendation: ask upstream first |
| D5 | Remote Settings gains run-time dependencies it did not have (Kirigami, KColorScheme, the library; Qt 6.11) | Open. #24 implements it and cannot be merged without it |
| D6 | The felt changes, none visible in a picture. In Remote Settings (#24): (1) OK acts on release, not on press, on rows and Save, Space too; (2) a held OK or Back acts once; (3) Back during the 140 ms page fade is ignored, including the fade back after a save; (4) the mouse Back button goes back; **(5) new, found by the reference migration: `Qt.Key_Select` now chooses a list row; before, rows took Return, Enter and Space only.** In Stremio TV (#59): a held Back acts once; the mouse Back button goes back | Open. (5) was not on the list the owner was first told about; #24 asks for it to be confirmed |
| Couchside test wheel | Pin the test wheel to the shipped Qt minor (6.11.x) and move wheel, runtime and BaseApp together later | Open: a reading of the owner's answer "This is update" to the pinning question, to be confirmed in the Couchside pull request |

Settled: D1 (the pinned library is installed system-wide on the test television; the suite only checks and advises), D3 (the Couchside `BackHandler` pilot is approved; the wheel pin inside it is the row above), D7 (Stremio TV keeps "Exit Stremio TV?").

## Open items that are not components

| Item | Owner | State |
|---|---|---|
| System-wide install of the pinned library on the test television | Owner (needs root) | Installed on 10 December 2026 against Qt 6.12.0; to be repeated after each Qt update until neon packages the library. It has no `BUILD-INFO`, so `doctor` (#29) knows it only as "built for 6.12" and would not notice a patch-level Qt update |
| Wording in #29 about component pins | Author of #29 | Contracts section 13 and the `versions.toml` comment to say "copy of the pin" for CI scripts and Flatpak manifests |
| An automated check that the copies equal the pin | Not assigned | Not built. Proposed place: the suite's cross-repository tests |
| Held keys (auto-repeat) on `EnterKeyHandler` and `BackHandler` | | Read from source only. Qt Quick Test cannot send auto-repeat events; H4 is the evidence. The Couchside pilot's Python test may be able to send one |
| ARM64 build and run | Whoever has the board | Not run |
| Whether a plugin built on one Qt minor loads on the next without a rebuild | Foundation, run 2 | Observed once (6.11.1 build under 6.12.0: loads, 5 of 5). The rule as implemented in #29: any difference is a warning to rebuild |
| Upstream proposals | Owner decides what, if anything, is sent | Listed in [BIGSCREEN_UI_UPSTREAM_OPPORTUNITIES.md](BIGSCREEN_UI_UPSTREAM_OPPORTUNITIES.md); nothing sent |
| Pictures branch `ui-pictures/adopt-bigscreen-ui-settings` in bigscreen-remote (123 pictures) | Author of #24 | To be deleted after review |
