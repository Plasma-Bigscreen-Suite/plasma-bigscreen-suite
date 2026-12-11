# Bigscreen UI adoption: migration tracker

Status of every component named in [BIGSCREEN_UI_COMPONENT_MATRIX.md](BIGSCREEN_UI_COMPONENT_MATRIX.md), in the order of [BIGSCREEN_UI_MIGRATION_PLAN.md](BIGSCREEN_UI_MIGRATION_PLAN.md). The suite-wide audit tracker is [AUDIT_TRACKER.md](AUDIT_TRACKER.md); this continues its item LRS-12.

**Snapshot of 11 December 2026 (UTC).** Five implementation pull requests exist. Two were merged by the owner on 11 December 2026 (UTC) and are released: step 0, the suite's pin and warnings (plasma-bigscreen-suite #29, in suite release v0.6.0), and step 3, Stremio TV's Back conventions (stremio-tv #59, in Stremio TV release v0.10.5). Three are open as drafts with all CI checks green: step 1, Remote Settings, the reference migration (bigscreen-remote #24); step 2, Bridge Status (bigscreen-bridge #35); and step 4, the Couchside pilot (couchside #43). **No draft has been reviewed by the owner, and no hardware check has been done for any step, the two merged ones included.** No released screen imports the library yet, so on every television Remote Settings, Bridge Status and Couchside behave as before, and the new `doctor` and `install` warnings of v0.6.0 stay silent. The one released change a person can feel is Stremio TV's: a held Back acts once, and the mouse Back button goes back.

Library pin: `ef7d939b8de6485ae2a64a7bce21182cd7991df6` ([BIGSCREEN_UI_DEPENDENCIES.md](BIGSCREEN_UI_DEPENDENCIES.md)). Test and hardware check numbers (T1, H1 and so on) are from [BIGSCREEN_UI_TESTING.md](BIGSCREEN_UI_TESTING.md). Owner decisions (D1 to D7) are in the plan.

How to read the results here: test counts are those each pull request's author ran and reported in its description, with where they ran. They were not re-run for this tracker. Pull request states, heads and CI states were read from GitHub on 11 December 2026 (UTC) for the head commit named. "Offscreen" always means no display, a private home and a private bus; it never means the live session.

Status values: **Not started**; **In progress** (work begun, no pull request); **Draft PR open, not merged, awaiting owner review**; **Awaiting human validation** (reviewed, automated tests pass, hardware checks pending); **Merged, hardware checks pending** (merged by the owner; the checks that need the television are still open); **Merged and validated** (no row has this); **Retained** (decided not to migrate; reason in the matrix); **Deferred** (waits for a decision); **Blocked**.

Update rule: this file is updated centrally, in the pull request that carries these documents (plasma-bigscreen-suite #28), from the descriptions of the implementation pull requests. Component repositories do not open documentation pull requests for it. "Test results" never says "passed" without a count and where it ran.

## Pull requests

| Step | Repository | Pull request | Branch | Head read | Status | CI on that head |
|---|---|---|---|---|---|---|
| Foundation | plasma-bigscreen-suite | [#28](https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/pull/28) | `docs/bigscreen-ui-migration` | this branch | Draft PR open, not merged, awaiting owner review | see the pull request |
| 0 | plasma-bigscreen-suite | [#29](https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/pull/29) | `build/package-bigscreen-ui` | `5704ff7` (two commits); merge commit `0ffd201` on `main` | **Merged by the owner on 11 December 2026 (UTC).** Released in v0.6.0. Hardware check H10 pending | All checks green before the merge: lint, unit, component, integration, cross, package, dependency review, CodeQL |
| 1 | bigscreen-remote | [#24](https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote/pull/24) | `ui/adopt-bigscreen-ui-settings` | `7931435`, a merge of `main` into the branch on top of `df07c0b`, the last commit of the change itself | Draft PR open, not merged, awaiting owner review | All checks green on `7931435`: `ci` lint, unit, component; `ui` component and integration (Fedora 45); dependency review; CodeQL. The description reports CI for `df07c0b`, which was also green |
| 2 | bigscreen-bridge | [#35](https://github.com/Plasma-Bigscreen-Suite/bigscreen-bridge/pull/35) | `ui/adopt-bigscreen-ui-status` | `01b267d` (three commits) | Draft PR open, not merged, awaiting owner review | All checks green: `ci` lint, unit, component, integration (the status test image builds the library at the pin); `py312` unit and component; dependency review; CodeQL |
| 3 | stremio-tv | [#59](https://github.com/Plasma-Bigscreen-Suite/stremio-tv/pull/59) | `ui/back-key-conventions` | `5dbaec3` (three commits); merge commit `6f38582` on `main` | **Merged by the owner on 11 December 2026 (UTC).** Released in v0.10.5. Hardware checks S1 and S2 pending | All checks green before the merge: lint, unit, component, integration, package, dependency review, CodeQL |
| 4 | couchside | [#43](https://github.com/Plasma-Bigscreen-Suite/couchside/pull/43) | `ui/use-upstream-back-handler` | `0be4af3` (two commits: `cd133ac` is the change; `0be4af3` pins the test wheel and can be dropped by itself) | Draft PR open, not merged, awaiting owner review | All checks green: lint, unit, component, integration (which builds the Flatpak and runs the tests inside it), dependency review, CodeQL |

The plan's order said step 2 waits for step 1 to be merged and validated, and step 4 for steps 1 and 2. Steps 2 and 4 were written, and have draft pull requests, before step 1 was reviewed, which departs from the plan as first written. The plan now states the condition as one on merging: nothing from step 2 or 4 is merged before step 1 has been reviewed and its hardware checks recorded. Until then they stay drafts, and what step 1's review changes is carried into them.

#29 was cut from `main`, not from #28, and the two did not touch the same files. After #29 was merged, `main` was merged into #28's branch (a normal merge, no conflict), so this branch now contains `versions.toml` with the pin, `docs/install.md` and contracts section 13 as merged. #24, #35 and #43 do not need #29 to work; #29 is what makes the suite's `doctor` and `install` speak about a missing library for Remote Settings and Bridge Status. It says nothing about Couchside.

Step 4's branch is `ui/use-upstream-back-handler`. An earlier version of this tracker and of the implementer brief named it `ui/adopt-bigscreen-ui-back`; no branch of that name was pushed.

## Foundation and step 0: plasma-bigscreen-suite

| Repository | Existing custom component | Selected upstream equivalent | Migration status | PR link | Test results | Dependency requirements | Removed custom code | Remaining blockers | Human validation requirements |
|---|---|---|---|---|---|---|---|---|---|
| plasma-bigscreen-suite | (none) Audit, matrix, plan, dependency strategy, test plan | n/a | Draft PR open, not merged, awaiting owner review | #28 | Documents only. Library build and import proof on the test television, offscreen: run 1 on Qt 6.11.1, 5 of 5 Qt Quick Test results; run 2 on Qt 6.12.0 and KDE Frameworks 6.32.0 (the tested set), 5 of 5 and 14 of 14 pattern results, against the system install and the private prefix | n/a | n/a | Owner decisions D2, D4, D5, D6 and the Couchside test wheel | Owner reads the plan and answers the open decisions |
| plasma-bigscreen-suite | (none) Central pin in `versions.toml`; detection (`bigscreen_ui.py`); `doctor` findings; `install` notice; `uninstall` keeps the private prefix; contracts section 13; `docs/install.md` section | n/a | **Merged 11 December 2026 (UTC), released in v0.6.0; hardware check pending** | #29 | Reported in #29, on the test television (KDE neon 24.04, Python 3.12.3), private home and buses: `ruff check` and `ruff format --check` clean (127 files); `pytest --cov`: 727 passed in 216.81 s, 4,287 statements, 0 missed, 100%. Committed tests: 16 component tests in `tests/component/test_suite_bigscreen_ui.py`; unit tests for the reader (14 invalid-table cases among them); and `tests/integration/test_bigscreen_ui.py`, which runs the released command end to end (3 passed: module missing, built for another Qt, uninstall keeps the prefix). Run for the pull request and not committed: a comparison of the released program's output with `main`'s at `a7c0ad8`, 11 passed. On a television where no screen imports the module, `install`, `doctor` and `uninstall` output and exit statuses are byte-identical to before; with a finding, they are identical once the `warning: bigscreen-ui` block is removed. The Qt-mismatch finding was exercised with fixtures only | The installer stays standard library only. It may run `qtpaths6 --query QT_INSTALL_QML` (read only), and only when an installed screen imports the module | None: additive (19 files, 1,110 lines added, 22 removed) | None for the merge. Not verified: ARM64; a distribution that packages the library; a real Qt upgrade on a television; a patch-level Qt change for a copy without `BUILD-INFO` (the `/usr` install has none, see "Known limits"). A missing `kde-qmlmodule.version` is not reported. Package names in the printed commands are KDE neon's | None of its own. H10 exercises it: after a Qt update, `doctor` should name the rebuild |

## Step 1: bigscreen-remote (reference)

All rows: draft PR open, not merged, awaiting owner review; bigscreen-remote #24. The results, requirements and hardware checks common to all rows are in the sections after the table.

| Repository | Existing custom component | Selected upstream equivalent | Migration status | PR link | Test results | Dependency requirements | Removed custom code | Remaining blockers | Human validation requirements |
|---|---|---|---|---|---|---|---|---|---|
| bigscreen-remote | `Main.qml` page stack (`QQC2.StackView` with own transitions) | `StackView`, six transitions set to today's (140 ms fade in on push, pop and replace; exits `null`), now in the new `App.qml` | Draft PR open, not merged, awaiting owner review | #24 | `tst_navigation.qml`, part of the 48 results below: push, pop, Back ignored during the fade, the fade is today's | Module at the pin; Qt 6.11; Kirigami, KColorScheme at run time | None (type swap) | D5, D6; owner review | H2, H3, H6 |
| bigscreen-remote | `Main.qml` `goBack()` on Escape and Back; `Page.qml` `Keys.onPressed` | `BackHandler` (the stack's own, plus one on `App.qml`'s scope that quits at depth 1). `goBack()` stays for pages that leave by themselves | Draft PR open, not merged, awaiting owner review | #24 | T5, T6, T7, T8, T9, T10 pass (in the 48). Held Back (T4): not run | as above | `Page.qml`'s Escape and Back block | as above | H2, H3, H4, H5 |
| bigscreen-remote | `MenuPage.qml` row delegate (plain item with key handlers and a `MouseArea`) | `ButtonDelegate` with today's card as `background` and today's content as `contentItem`; `containmentMask: background`; caption height as top inset and top padding; disabled rows still focusable, half opacity on both items | Draft PR open, not merged, awaiting owner review | #24 | `tst_menupage.qml`, in the 48: T1, T2, T3 (Return, Enter, Select, Space once each), T12, OK on release, disabled row, row geometry, T40. Held OK (T4): not run | as above | Return, Enter and Space handlers; the `MouseArea` | as above, and **Select on rows is new behaviour, flagged for sign-off (D6)** | H1, H4, H5, H6, H8 |
| bigscreen-remote | `TextPage.qml` "Save" (`QQC2.Button` with key handlers) | `Button` with today's `background` and `contentItem`, paddings 6/6/8/8 (Qt Basic's) | Draft PR open, not merged, awaiting owner review | #24 | `tst_textpage.qml`: 10 results (8 before; "Save acts on release" and "a click on Save saves once" added), in the 48 | as above | Return, Enter and Select handlers | as above | H1, H9 |
| bigscreen-remote | `Main.qml` as the only entry file | Loader with a "cannot open" message page (no upstream type), `--self-test` | Draft PR open, not merged, awaiting owner review | #24 | `tests/qml-missing`: 9 passed; self-test exits 0 with the module and 1 without | Qt Quick only for the entry file, **and `org.kde.plasma.workspace.dbus`**, because `Backend` stays in `Main.qml`: without that module the window still fails entirely, as before, and no message page is shown | n/a (added, about 60 lines) | as above | H7 |
| bigscreen-remote | Launcher (`settings_app.py`, `cli.py`), `install.sh` | n/a | Draft PR open, not merged, awaiting owner review | #24 | Python tests in the repository's own suite (see below) | Private prefix put first on `QML_IMPORT_PATH` when it holds the module; `install.sh` warns without failing | n/a | as above | None |
| bigscreen-remote | `MenuPage.qml` `ListView`; confirmation and choice pages; `TextPage.qml` `QQC2.TextField`; `Page.qml` frame; capture and about pages; `Backend.qml` | `ListView`, `Dialog`, `ComboBoxDelegate`, `TextField`, `Page` considered | Retained | n/a | n/a | n/a | n/a | n/a | None. The capture page got no `BackHandler`: the daemon's router takes the remote's next key, so Back never reaches Qt there |
| bigscreen-remote | `scripts/test-ui.sh`, `tests/qml/`, CI job `ui` | n/a | Draft PR open, not merged, awaiting owner review | #24 | See below | CI container `fedora:45` by digest (Qt 6.11.2, KDE Frameworks 6.30); `ubuntu:24.04` has Qt 6.4 and cannot run the tests. `scripts/ci-ui-setup.sh` builds the library at the pin on every run and installs `plasma-workspace` and `python3-dbus-next` | n/a | The script holds a copy of the pin (below) | None |

### Step 1: recorded results

As reported in #24. On the test television: KDE neon 24.04, `qml6 --version` Qml Runtime 6.12.0, KDE Frameworks 6.32.0, offscreen, software backend, private home, `dbus-run-session`, `nice`; library from the system install in `/usr` (0.1.0, `ef7d939`), `QML_IMPORT_PATH` unset. The counts are higher than in the first version of this tracker because three later commits (`f7c4b78`, `718c946`, `df07c0b`) added tests for parts that had no component or integration coverage; they change no product file.

| Command | Result |
|---|---|
| `sh scripts/test-ui.sh` | `tests/qml`: 48 passed, 0 failed, 0 skipped. `tests/qml-missing`: 9 passed, 0 failed, 0 skipped. Self-test: 0 with the library, 1 without |
| The same at `f0d7059` with `QML_IMPORT_PATH` at the private build | 46/0/0, 9/0/0, self-test 0 and 1 (not repeated after the later test commits) |
| `sh scripts/test-ui-integration.sh` (keys, real `Backend.qml`, D-Bus, real settings service on a private bus, then the saved file; and the launcher) | 7 passed, 0 failed, 0 skipped, in five flows. Launcher without a private build and with the library hidden: the app shows its message. Launcher with a private build: the pages open. Saved-file check passed (the three changes are in it, everything else kept, `config.toml.bak` is the original) |
| `python -m pytest --cov` | 1,088 passed, 1 failed, coverage 100%. The failure, `test_install_warns_when_the_app_cannot_run`, fails the same way on the base commit `0f8da7b` on that machine: it assumes there is no `/usr/bin/qml6`. It passes in CI |
| `ruff check . && ruff format --check .` | Clean; 91 files |
| The new QML tests against the base commit's `ui/` | 8 fail there, as intended: Select on a row, OK on release (rows and Save), accessible names, the caption click, row geometry and opacity, no `App.qml` |
| CI, as reported for `df07c0b` | `ui / component` on Fedora 45, Qt 6.11.2, library built at the pin: 48 passed, 9 passed, self-test 0 and 1; `ui / integration`: 7 passed, both launcher checks and the saved-file check. All checks are also green on the present head `7931435` (read from GitHub; counts not read) |

Not run, with the reason given in #24: T4 (held OK or Back: Qt Quick Test cannot send auto-repeat events; read from the library's source only); T34 (GPU backend: offscreen is always the software backend); T35 (long labels, right to left).

Look comparison (run in the session that prepared the pull request, by a scratch harness that is not committed):

- **38 states at each of 1280x720, 1920x1080 and 3840x2160, all identical, with no tolerance and nothing masked.** The 38 are the 13 pages `--page` opens, the 22 pages reached only by keys, and the row and Save states (an unusable row highlighted and not, the `when` row, Save focused and unfocused).
- The base (`0f8da7b`, the commit the branch starts from) was drawn three times first. The three runs agree with each other on every pixel: 3 pairs of runs x 38 states x 3 sizes = 342 of 342 comparisons identical. The branch was then compared with each of the three base runs: 342 of 342 identical.
- This replaces the earlier result in this tracker ("39 of 39 start-up pictures identical; 22 key-driven pictures not proven identical"). The noise that made the key-driven pictures unprovable was traced to five causes in the harness and removed: a window grab that read stale pixels of the page fade from the software renderer's backing store; the list's own scroll animation, which is not an `Animation` object and was still running when keys were sent faster than frames; the text cursor's blink; the countdown on the "Add a button" page; and the fixed 2.5 s wait of `scripts/ui-shots.sh`. They are listed with their remedies in [BIGSCREEN_UI_TESTING.md](BIGSCREEN_UI_TESTING.md).
- No (c) item: no unintended visible difference was found. The message page is new and has no "before"; its picture is on the pictures branch.
- Pictures: branch `ui-pictures/adopt-bigscreen-ui-settings` in bigscreen-remote, to be deleted after review.

Size: Remote's UI QML grew by 90 lines. #24 gives 1,192 to 1,282 for the files it touched; counting the untouched `Backend.qml` (91 lines) as the matrix does, 1,283 to 1,373 (counted with `git show <commit>:ui/*.qml | wc -l` at `0f8da7b` and `f0d7059`). About 24 lines of custom key and pointer handling were removed; the loader, message page and self-test add about 60, the delegate's geometry about 20, and 13 lines pass the window's values on to `app`. The migration buys a shared convention, not fewer lines.

### Step 1: human validation (H1 to H10), all pending

None has been done. They need the live session, the real remotes, CEC and the on-screen keyboard. #24 claims nothing about the television. The numbers are those of [BIGSCREEN_UI_TESTING.md](BIGSCREEN_UI_TESTING.md).

| # | For Remote Settings |
|---|---|
| H1 | OK once per press with the CEC remote and the air remote; whether the live platform theme's button keys make Select or Space act twice, or make other keys act on a row |
| H2 | Back from three levels deep, one press at a time, then close from the first page |
| H3 | Fast Back during a page change, and Back straight after a save (it is ignored during the fade back) |
| H4 | Held Down through a list, held OK, held Back: one action each. This is the only evidence there will be for held keys |
| H5 | Air-mouse click on a row; the mouse Back button; and on "Add a button", whether the mouse Back button leaves the page (it does if the daemon does not capture the air remote's mouse buttons) |
| H6 | Look on the panel. The pictures are now identical for all 38 states, but they are offscreen drawings by the software renderer, so the panel and the GPU renderer are still to be looked at |
| H7 | The message page, readable from the sofa (by pointing the screen at an empty import path, never by removing files from `/usr`) |
| H8 | Orca reads the row titles |
| H9 | The on-screen keyboard on the text pages |
| H10 | After a Qt update: the screen opens, or shows the message page and `doctor` names the rebuild |

## Step 2: bigscreen-bridge

All migrated rows: draft PR open, not merged, awaiting owner review; bigscreen-bridge #35, head `01b267d`, three commits (`7b98d4c` the change, `a5cef5b` a test that `launch.sh` copies every top-level QML file, `01b267d` a fix that starts the bridge reader when the window opens, as before). Results and hardware checks are in the sections after the table.

| Repository | Existing custom component | Selected upstream equivalent | Migration status | PR link | Test results | Dependency requirements | Removed custom code | Remaining blockers | Human validation requirements |
|---|---|---|---|---|---|---|---|---|---|
| bigscreen-bridge | `components/Card.qml` background from the private `org.kde.bigscreen` module | `BigscreenUI.DelegateBackground` from `org.kde.bigscreen.ui`, with the same four properties. The public file was compared with the private one: they differ in the licence line, an unused import, a border width that became a public property (still 2) and a `checked` tint that a card, which has no `checked`, never shows | Draft PR open, not merged, awaiting owner review | #35 | `tst_fixtures` and `tst_live` (below). Look comparison: every picture identical, so the public background draws what the private one drew, pixel for pixel, at all three sizes | Module at the pin instead of `plasma-bigscreen`'s private module; Qt 6.11 or newer; Kirigami and KColorScheme (already there with Plasma Bigscreen) | The private import. `git grep -n 'org.kde.bigscreen\b' -- '*.qml'` without `bigscreen.ui` is empty in the repository | D6 (two felt changes); owner review of step 1 before merge; contracts section 13 (see "Open items") | #35's H1 and H6 |
| bigscreen-bridge | `main.qml` Escape, Back, Backspace handling in the page's `Keys.onPressed` | `BigscreenUI.BackHandler` on the page's `FocusScope` in the new `App.qml`, calling one `back()` that folds the open card or closes. Backspace stays in `Keys.onPressed` and calls the same `back()` | Draft PR open, not merged, awaiting owner review | #35 | `tst_live` (every Back folds an open "data sources" panel once; a mouse Back press alone does nothing), `tst_live_back` (Escape, Back, Backspace and mouse Back each close), `tst_bridge_flow`. Held Back: not run (Qt Quick Test cannot send auto-repeat) | as above | Escape and Back cases of the key handler | as above | #35's H2, H3, H4, H5 |
| bigscreen-bridge | `components/UpdateSection.qml` Back while it asks "Update anyway?" | `BigscreenUI.BackHandler` with `enabled: confirming`, which answers "Cancel"; being nearer the focus than the page's handler, it wins. Backspace stays in the key handler | Draft PR open, not merged, awaiting owner review | #35 | `tst_update` (Back, Backspace and mouse Back each cancel the question once and send nothing); `tst_bridge_flow` (each Back cancels and `systemctl` is not called; then "Update anyway" starts the unit once) | as above | Escape and Back cases | as above | #35's H2, H3 |
| bigscreen-bridge | `main.qml` as the only entry file (a `QQC2.ApplicationWindow` that imports Kirigami) | **Kept as a `QQC2.ApplicationWindow`** that imports `QtQuick.Controls` and Kirigami, because the window's background, palette and default font come from it and a plain `Window` would draw differently. It loads the page (`App.qml`) with a `Loader` and shows a message page when the library is missing, too old or built for another Qt. It compiles `App.qml` and `components/Card.qml` before loading, because an attached type the library lacks compiles silently. `--self-test` and `--shot FILE` are new | Draft PR open, not merged, awaiting owner review | #35 | `qml-missing/tst_missing_module`: 4 passed (message shown and focused, names the library and `doctor`, no cards; seven keys close it, Down and Left do not). Self-test exits 0 with the library and 1 without | Kirigami and Qt Quick Controls stay imports of the entry file: without them the whole window fails to open, as before the change, and no message is shown. Without `org.kde.plasma.workspace.dbus` the page opens and says "Connecting..." for ever, as before; the message page is not shown for that | n/a (added) | The design rule "the entry file imports `QtQuick` and `QtQuick.Window` only" does not hold here; contracts section 13 states that rule (see "Open items") | #35's H7 |
| bigscreen-bridge | `run.sh`, `launch.sh`, `scripts/install-tv.sh` | n/a | Draft PR open, not merged, awaiting owner review | #35 | `tests/test_install.sh` through `tests/component/test_installer.py`; `tests/unit/test_status_screen_imports.py` | `run.sh` passes `--setenv=QML_IMPORT_PATH=...` to the `systemd-run` unit when the suite's private build holds the module, ahead of any existing value. `install-tv.sh` and `launch.sh` also copy `App.qml`; `install-tv.sh` warns without failing when the library is in none of Qt's QML folder, `QML_IMPORT_PATH` or the private build | n/a | as above | #35's H9, H10 |
| bigscreen-bridge | `QQC2.Label` in 12 files | `Label` | Deferred | | | | | Low value; not part of #35 | H6 if done |
| bigscreen-bridge | Card OK handling; update pills; `ListView`; `Pill`, `Tile`, `Bar`; sections; `Ui.qml`; `LiveSource.qml` | `EnterKeyHandler`, `Button` with `KeyNavigationGroup`, `ListView`, `Badge`, `ProgressBar`, `Units` considered | Retained | n/a | n/a | n/a | n/a | n/a | None. `LiveSource` stays a `Loader` in the window, active from the start, exactly as on `main` |
| bigscreen-bridge | `bigscreen-status/tests/` (six files on `main`), `tests/run.sh`, `tests/Dockerfile` | n/a | Draft PR open, not merged, awaiting owner review | #35 | See below | The test image is KDE neon's with Qt 6.12, so the Qt 6.4 problem Remote's CI had does not apply. `bigscreen-status/tests/build-bigscreen-ui.sh` builds the library at the pin in the image (a copy of the pin). The image also installs the television's runtime lock with hashes | n/a | Held-Back tests cannot be written in Qt Quick Test | None |

### Step 2: recorded results

As reported in #35. On the test television: KDE neon 24.04, Qt 6.12.0, KDE Frameworks 6.32.0, Plasma 6.8.4, the library built at the pin; offscreen, software backend, private home and `XDG_*` folders, `dbus-run-session`.

| Command | Result |
|---|---|
| `bigscreen-status/tests/run.sh` | `tst_live` 13, `tst_live_back` 6, `tst_update` 13, `tst_nostatus` 3, `tst_absent` 3, `tst_fixtures` 6, `qml-missing/tst_missing_module` 4, `qml-integration/tst_bridge_flow` 6: all passed. Self-test exits 0 with the library and 1 without; `--shot` writes a 1920x1080 picture. On `main` (`2922097`) the six original files give 9, 3, 12, 3, 3 and 6 results, 36 in all |
| `pytest tests/unit tests/component` on Python 3.12 | 1,023 passed (includes `tests/test_install.sh` through `test_installer.py`) |
| `ruff check`, `ruff format --check`, `shellcheck` over CI's lists | Clean |
| The new tests against `main` | They fail only where behaviour is meant to change: mouse Back (in `tst_live`, `tst_live_back`, `tst_update` and three cases of `tst_bridge_flow`), the missing-module test and the self-test. Every other new case passes on `main` too, which shows that Return, Enter, Select, Escape, Back, Backspace and pairing are unchanged |
| CI on `01b267d` | All checks pass |

Not run: a held Back (Qt Quick Test cannot send auto-repeat events; read from the library's source); anything on the television's display.

Look comparison (run in the session, by a scratch harness that is not committed):

- **83 states at each of 1280x720, 1920x1080 and 3840x2160: 249 pictures, 0 differing pixels**, base against base and base against branch, with no tolerance and no masked region. Base is `main` at `2922097`.
- The 83 states: nine fixture scenarios; eleven cards, each folded and with "data sources" open, for the `healthy` and `unpaired` scenarios; live mode through the stand-in bridge with eleven starting cards, thirteen update states, the update question, "Update anyway" chosen and cancelled; a bridge without the status interface; no bridge. States are reached through start-up arguments and the stand-in bridge's test interface; keys are used only inside the update card.
- Base against base differed at first. Four causes were found and removed in the harness, none in the product: the `Ui` singleton carried the previous window's scale into the next window; the software renderer's partial repaints left a stale row; ages and countdowns moved with the clock; FreeType's glyph cache kept a glyph as first drawn. See [BIGSCREEN_UI_TESTING.md](BIGSCREEN_UI_TESTING.md).
- **The comparison found one real difference, which was fixed in the product.** A first version started the bridge reader only after the page had loaded; at 3840x2160 the first live window then began 10 pixels lower. Commit `01b267d` puts the reader back where it was. No key test could have seen this.
- Pictures: branch `ui-pictures/adopt-bigscreen-ui-status` in bigscreen-bridge (three states before and after at each size, and the new message page); pictures only, not for merging.

Size, as reported: product files 346 lines added and 190 removed, of which 189 are the page moved from `main.qml` to `App.qml`; tests 617 added, 21 removed; documentation 49 added, 7 removed; 23 files in all. The screen grew, as Remote's did.

### Step 2: felt changes and what did not change

Two felt changes, neither visible, both awaiting the owner's sign-off (D6):

1. A held Back acts once. Before, a held Back folded the open card and then closed the screen on the repeat. Read from the library's source, not tested.
2. The mouse (air-mouse) Back button works: it folds an open "data sources" panel, closes the screen, and answers "Cancel" to the update question. It acts on release; a press alone does nothing. Before, it did nothing.

Unchanged, and tested: OK (Return, Enter, Select) acts on press, once, as the card's own key; Space does nothing; Backspace still folds, closes and cancels, and a held Backspace still repeats; Up, Down, Left and Right are untouched. Back is ignored while the window is not the active window; that is the library's rule, and the screen asks to be activated at start-up as before.

### Step 2: human validation, all pending

#35 lists ten checks and numbers them H1 to H10 itself. **Its numbers are not those of [BIGSCREEN_UI_TESTING.md](BIGSCREEN_UI_TESTING.md)**; the last column gives the nearest check there.

| #35's number | Check | Testing document |
|---|---|---|
| H1 | Open the screen on the television with fixtures, then live, and compare with the pictures | H6 |
| H2 | The remote's Back (CEC and the Bigscreen remote): fold, close, and "Cancel" on the update question | H2 |
| H3 | The air-mouse's Back button: the same three, on release | H5 |
| H4 | Hold Back: it acts once (the card folds; the screen stays open) | H4 |
| H5 | Backspace on a keyboard: unchanged | none (T7 is its automated form) |
| H6 | The focused card's shadow with the GPU renderer (the software renderer draws none, before and after alike) | H6 |
| H7 | Start without the library (an empty prefix) and see the message page; OK closes it | H7 |
| H8 | A screen reader reads the cards as before | H8 |
| H9 | `install-tv.sh` on a television without the library prints the warning; with it, nothing | none |
| H10 | `bigscreen-suite doctor` names the Bridge Status screen as needing the library | H10 covers the Qt-update case |

## Step 3: stremio-tv, and the other repositories without QML to migrate

| Repository | Existing custom component | Selected upstream equivalent | Migration status | PR link | Test results | Dependency requirements | Removed custom code | Remaining blockers | Human validation requirements |
|---|---|---|---|---|---|---|---|---|---|
| stremio-tv | Back handling: each auto-repeat of a held Back was a new press (`ui/js/nav.js`; in `ui/js/player.js` a held Back hid the controls and then closed the player); the mouse Back button was ignored | Conventions of `BackHandler` only. No library, no QML: the web interface is kept. `nav.js` returns on `e.repeat` in its Back branch; `player.js`'s existing repeat check is widened to Back; `mouseup` with button 3 is routed through the same `onKeyDown` path as the key, so the player, trailer and modals handle it. `ui/js/profiles.js` needed no change (it hands Back on to `Nav`) | **Merged 11 December 2026 (UTC), released in v0.10.5; hardware checks pending** | stremio-tv #59 | Reported in #59. On a KDE neon 24.04 build host (headless Chromium, private home, `dbus-run-session`): lint exit 0; unit 83 of 83; component 487 of 487 (`ui.test.js` alone 193 of 193). Component-level line coverage: `nav.js` 100%, `trailer.js` 98.66%, `player.js` 99.1% (the uncovered lines were uncovered before and are untouched). In CI on `5dbaec3`: integration 160 of 160 against the real Qt WebEngine and libmpv program on Weston, with the held key and the mouse button injected over DevTools; combined line coverage 100.0%. The component tests were seen to fail on `main`'s code; the integration checks were not run against `main` | None | None (5 files, 164 lines added, 5 removed; the product change is 11 lines added and 1 removed in `nav.js` and `player.js`) | None for the merge | S1 and S2 below |
| stremio-tv | Quit question "Exit Stremio TV?" | Upstream `QuitDialog` wording "Quit ...?" | Retained (owner's decision: keep the wording) | n/a | n/a | n/a | n/a | n/a | None |
| stremio-tv | The web interface as a whole | none (a QML library cannot be used from a web page) | Retained | n/a | n/a | n/a | n/a | n/a | None |
| VacuumTube | No interface of its own in the fork | none; nothing to migrate | Retained | n/a | n/a | n/a | n/a | n/a | None |
| filmmer | Already uses the library at `b5ad9c0` from the old URL | Align with the suite's pin | Deferred | | | | | D4; belongs upstream first | Its own interface re-test |
| ha-bigscreen-bridge | No Qt interface (a Home Assistant integration) | n/a | Retained | n/a | n/a | n/a | n/a | n/a | None |

An earlier version of this table called the last repository "bigscreen-homeassistant"; its name is `ha-bigscreen-bridge`.

Look check for #59 (run in the session, not committed; the harness is printed in the pull request's description): **10 screens at 1920x1080 only** (home, movie detail, series detail, discover, search, library, for you, add-ons, settings, the exit prompt), drawn by headless Chromium from the base `abd0397` twice and from the branch. Every screen is byte-identical in all three drawings; 22 of 22 checks passed. **The player overlay was not compared**: its pixels depend on a playing video. No other size was compared. Pictures: branch `look-proof/back-key-conventions` in stremio-tv, pictures only.

### Step 3: human validation, both pending

#59 is merged and released, and these two checks are still open. They decide whether the two changes do anything on the real television; neither can make things worse than before the change.

| # | Check | Why it cannot be automated |
|---|---|---|
| S1 | Hold the physical remote's Back on a detail page and in the player: one screen back, no exit prompt; in the player the controls hide and the player stays | Whether the remote's held Back arrives as key-down events with `repeat` set is a property of the remote and the input stack. The tests inject the repeat over DevTools, past Qt's own key delivery. If some remote set `repeat` on every press, Back would be ignored; OK already relies on the same assumption |
| S2 | Press a real mouse's (the air-mouse's) Back button in the interface, the player and a modal | Whether Qt WebEngine delivers mouse button 3 to the page as `mouseup` with `button === 3`, and whether anything in Chromium or Qt navigates on it first, was not verified: the tests inject the button over DevTools. If the view takes the button first, the new listener never runs and the old behaviour remains |

## Step 4: couchside

Pilot row: draft PR open, not merged, awaiting owner review; couchside #43, head `0be4af3`, two commits. `cd133ac` is the change. `0be4af3` pins the test wheel; it is separate, nothing in `cd133ac` depends on it, and it can be dropped by itself if the owner's answer meant something else (see "Open owner decisions").

| Repository | Existing custom component | Selected upstream equivalent | Migration status | PR link | Test results | Dependency requirements | Removed custom code | Remaining blockers | Human validation requirements |
|---|---|---|---|---|---|---|---|---|---|
| couchside | Back wiring: the window `Shortcut` for Back and Escape in `Shell.qml`, the application's only top-level Back | `BigscreenUI.BackHandler.onActivated: shell.goBack()` on the window, in the new `App.qml` (the former `Main.qml`, moved). `Shell.qml` keeps its `Shortcut` behind a new `backShortcut` switch, on by default and switched off by `App.qml`, because the wheel-based tests load `Shell.qml` alone, without Kirigami or the library. One Back path per window, never two. `goBack()` and its order (overlays, page, Now Playing, exit question) are unchanged | Draft PR open, not merged, awaiting owner review | #43 | `tests/real_library/back_keys.py` in Couchside's runtime with the library at the pin: 30 passed (25 key cases, 4 entry checks, 1 unfit module); the same file runs inside the built Flatpak in CI (`test_flatpak.py`, 6 of 6). `test_shell_back_qml.py`, `test_shell_qml.py` for the switch | Library as module `bigscreen-ui` in the Flatpak manifest at the suite's pin (a copy of the pin), built against the runtime's Qt 6.11.3 (the television's own Qt, 6.12.0, is irrelevant to it); about 2.7 MB added to the application; all of the library's licence texts installed, and the source named in the manifest. It must be rebuilt in the same change that moves the runtime | None. The Back wiring is two lines; `src/` changes by 164 lines added and 44 removed, mostly the entry file and the move to `App.qml` | D6 (three felt changes); confirmation of the wheel pin reading; owner review of step 1 before merge | #43's H1 to H10 (below) |
| couchside | `Main.qml` as the entry file (a `Kirigami.ApplicationWindow`) | `Main.qml` is now a small entry file that imports Qt Quick only and creates the window from `App.qml` with `Qt.createComponent` and `createObject` (a `Loader` cannot be used: since Qt 6.7 a `Window` created by a `Loader` in a window-less item is never shown). If that fails it logs one line and shows a full-screen message page in Couchside's own colours, naming the library, or Kirigami when Kirigami is the part that failed, and the repair command `flatpak update --user io.github.shreyasajj.Couchside` | Draft PR open, not merged, awaiting owner review | #43 | `test_entry_qml.py` (loads; names the missing or unfit part; the keys and clicks that close it; colours); `test_app.py` (the real application with a missing window part: message logged, the speaker still running) | Qt Quick only for the entry file | n/a (added) | as above. The brief said no message page was planned; #43 added one because the suite's `doctor` does not cover Couchside, so Couchside has to say it itself | #43's H9 |
| couchside | Test wheel `PySide6-Essentials>=6.8` (resolves to 6.12.1 while the Flatpak ships Qt 6.11.3) | n/a | Draft PR open, not merged, awaiting owner review; commit `0be4af3`, droppable | #43 | `tests/unit/test_test_wheel.py` keeps the range equal to the manifest's `runtime-version`. Proof that the commit can be dropped: the whole suite on the unpinned 6.12.1 wheel, 1,153 passed, 6 skipped (the Flatpak tests, no `flatpak-builder` on that host), coverage 100%; one manifest test failed in that run and was corrected before the push, after which the new and changed tests passed again on 6.12.1 (34) | `test` and `lint` extras become `PySide6-Essentials>=6.11.3,<6.12` | n/a | **The owner's confirmation.** This is one reading of the answer "This is update" | None |
| couchside | `Toast.qml` (no role for assistive technology) | Convention of `Toast` (alert role); no import | Not started (optional) | | | None | None | None | H8 of the testing document |
| couchside | Mouse Back when `Shell.qml` runs alone | Convention of `BackHandler` (mouse Back); no import | Not started (optional). With #43 the mouse Back button works in the real window through `BackHandler`; this row is only about `Shell.qml` loaded by itself, as the wheel-based tests load it | | | None | None | A look at what the real air-mouse sends | H5 of the testing document |
| couchside | `FocusButton`, `PillButton`, `Chip`, `ListRow`, `MediaCardItem`, `SetupPage` | `RoundButton`, `Button`, `Chip`, `ButtonDelegate`, `MediaCard`, `ScrollablePage` with delegates | Deferred | | | A PySide6 and module pair built from one Qt, in tests as well as in the Flatpak | | Wheel-based tests cannot load the module; revisit if the test set-up changes | H1 to H6 of the testing document |
| couchside | `ActionSheet`, `TvTextField`, `FocusRing`, `GradientFill`, `Theme`, `Icon`, `TopBar`, the pages, overlays, Now Playing, visualizer, QR | `Dialog`, `TextField`, `DelegateBackground`, `Units`, `NavigationBar`, `PlayerOverlay` and others considered | Retained | n/a | n/a | n/a | n/a | n/a | None |

### Step 4: recorded results

As reported in #43.

| Where | What | Result |
|---|---|---|
| CI on `0be4af3`, wheel pinned to 6.11.3 | The whole suite, including the Flatpak build and the tests inside the Flatpak | Unit 576, component 413, integration 176 passed, 0 skipped; `test_flatpak.py` 6 of 6 |
| Build host, Python 3.13, unpinned wheel 6.12.1 | The whole suite, `pytest --cov` | 1,153 passed, 6 skipped, coverage 100% (see the wheel row above) |
| Couchside's runtime (`io.qt.PySide.BaseApp//6.11`, Qt 6.11.3), library built in `org.kde.Sdk//6.11` at the pin, offscreen | `tests/real_library/back_keys.py` | 30 passed, 0 failed |
| Lint | `ruff check`; `scripts/lint-qml.py` | Clean; 42 QML files, 0 problems |
| The new tests against `main`'s sources | | 26 failed and 27 passed; the passing ones are behaviour that must not change |
| CI time | Flatpak tests | 11 min 14 s on `main` (`a3b8148`), 12 min 37 s on the branch; one run each |

A run of the real library on the television's own Qt is not possible: the television has only `python3-pyside6.qtcore`.

Look comparison (run in the session, by a scratch harness that is not committed; base `main` at `a3b8148`, branch `0be4af3`):

- **32 states at each of 1280x720, 1920x1080 and 3840x2160, 96 pictures per run, in two tiers. In each tier the base drawn twice is identical 96 of 96, and the branch is identical to the base 96 of 96**, with no tolerance.
- Tier "window": the whole application window in Couchside's Flatpak runtime (Qt 6.11.3, Kirigami, the library built at the pin). Tier "wheel": `Shell.qml` alone in a view under the PySide6 6.12.1 wheel, as the wheel-based tests load it.
- The 32 states: Now Playing (lyrics on, lyrics off, party mode), Search, Queue, Speakers, Guests, Settings, Logs, the visualizer in four modes; the screen after Back from nine places; the exit question, the action sheet and Back closing it, the group editor, the volume pop-up, search typing, the top bar, pairing, the admin code and the server question.
- Base against base differed at first in 4 to 8 of 96 pictures. Three causes were found and removed in the harness: FreeType's glyph cache, the software renderer's partial repaints, and a property written from Python whose binding stayed in place and switched an animation back on. See [BIGSCREEN_UI_TESTING.md](BIGSCREEN_UI_TESTING.md).
- Pictures: branch `ui-pictures/use-upstream-back-handler` in couchside (window tier, 1920x1080, and the new message page); pictures only.

### Step 4: felt changes

Three, none visible, measured before and after on the same runtime, all awaiting the owner's sign-off (D6):

1. A held Back acts once. Before, every auto-repeat ran `goBack()` again: holding Back on the Queue went to Now Playing, opened the exit question, closed it and opened it again.
2. The mouse (air-mouse) Back button goes back. It acts on release; before, it did nothing.
3. Escape with Shift or Ctrl held goes back. Before, it did nothing. This is unlikely to matter on a television.

Unchanged: Back still acts on the press; Alt+Left and Backspace still do nothing; Back from search typing, the top bar, party mode, the visualizer, pairing, the admin code, the server question, the group editor and the volume pop-up (25 cases).

The held-Back difference was measured with an auto-repeat key event sent from Python (`QCoreApplication.sendEvent` with a `QKeyEvent` whose auto-repeat flag is set). This is the suite's first automated evidence that `BackHandler` swallows auto-repeat. It is not equal to what a real remote's driver sends, so the hardware check stays.

### Step 4: human validation, all pending

#43 lists ten checks and numbers them H1 to H10 itself. **Its numbers are not those of [BIGSCREEN_UI_TESTING.md](BIGSCREEN_UI_TESTING.md).** Nothing was installed on the television during the work.

| #43's number | Check |
|---|---|
| H1 | The remote's Back (CEC or infrared) on every screen: an overlay closes, a page goes back, Now Playing asks to exit, Back answers no |
| H2 | Escape on a keyboard does the same |
| H3 | The air-mouse Back button goes back (new) |
| H4 | Holding Back on the real remote acts once (new) |
| H5 | Back while the on-screen keyboard is open in Search: the keyboard is an input method outside Couchside, and whether it takes Back first was not tested |
| H6 | Back still works after switching to another application and back (the handler needs the window to be active, as the old `Shortcut` did) |
| H7 | The look with the real GPU, compared with the installed version (the pictures are the software renderer's) |
| H8 | Installing the CI Flatpak bundle as an update over the installed application |
| H9 | After that update the application opens normally and the message page does not appear |
| H10 | Party mode, the lyrics and visualizer screens and speaker selection, used once with the remote |

## Step 5: plasma-glance, plasma-ambient, plasma-assist

| Repository | Existing custom component | Selected upstream equivalent | Migration status | PR link | Test results | Dependency requirements | Removed custom code | Remaining blockers | Human validation requirements |
|---|---|---|---|---|---|---|---|---|---|
| plasma-assist | `overlay/qml/Settings.qml` and `SettingsModel::key()` | `ScrollablePage`, `ButtonDelegate`, `SwitchDelegate`, `ComboBoxDelegate`, `Dialog`, `BackHandler`, `KeyNavigationGroup` | Deferred | | | Would raise Qt 6.4 to 6.11 and add Kirigami, KColorScheme | Would move key routing out of 1,195 lines of C++ | D2 (recommendation: no) | H1 to H9 |
| plasma-glance | `qml/Settings.qml` and `SettingsController::key()` | as above | Deferred | | | Would raise Qt 6.8 to 6.11 and end "no KDE Frameworks" | Would move key routing out of 913 lines of C++ | D2 | H1 to H9 |
| plasma-ambient | `qml/Settings.qml` and `SettingsController::key()` | as above | Deferred | | | as Glance; releases are built with a Qt 6.8.3 SDK | Would move key routing out of 1,724 lines of C++ | D2 | H1 to H9 |
| plasma-glance | Passive cards, quick menu, camera, picture, video and web views (14 files) | `Toast`, `BusyIndicator`, `PlaceholderMessage`, `ContextDrawer` considered | Retained | n/a | n/a | n/a | n/a | n/a | None |
| plasma-ambient | Screensaver layers, clock, credits, scene preview (7 files) | `BackdropImage`, `AmbientBackground` considered | Retained | n/a | n/a | n/a | n/a | n/a | None |
| plasma-assist | Voice overlay (7 files) | none | Retained | n/a | n/a | n/a | n/a | n/a | None |

## Not migrated, and why

Unchanged by the implementation pull requests. The reasons are given in full in the matrix and the plan.

| Repository | Why it is not migrated |
|---|---|
| VacuumTube | The fork adds no interface of its own. There is nothing to migrate |
| filmmer (Flimmer) | It already uses the library, at an older commit (`b5ad9c0`) from the library's former address. Bringing it to the suite's pin is a change that belongs in its upstream first: decision D4 |
| ha-bigscreen-bridge | A Home Assistant integration; it has no Qt interface |
| plasma-glance, plasma-ambient, plasma-assist | Their settings windows are drawn by QML but driven by C++ controllers that receive every key, and the library is focus-driven. Adopting it would move tested C++ into QML and raise Qt 6.8 (Assist's overlay: 6.4) and "no KDE Frameworks" to Qt 6.11 with Kirigami: decision D2, recommendation "leave them". Their passive overlays, the screensaver and the voice overlay take no input |
| stremio-tv (the interface itself) | A web page in Qt WebEngine cannot use a QML library. Only two Back conventions were followed (#59) |
| couchside (everything on screen) | Couchside keeps all its own components and its look. Only the non-visual `BackHandler` is taken (#43) |

## Copies of the pin

`versions.toml` (`[libraries.bigscreen-ui]`, on `main` since #29 was merged) is the suite's one pin. Nothing a television runs names a commit. A repository whose CI must build the library, or whose Flatpak bundles it, holds a copy of the commit; a copy must equal the pin. **The copies are kept in step by hand**: no automated check compares them across repositories, and the pull request that moves the pin changes every row of this table in the same round. See [BIGSCREEN_UI_DEPENDENCIES.md](BIGSCREEN_UI_DEPENDENCIES.md), "The pin". Each file below was read at the head named in "Pull requests" on 11 December 2026 and holds `ef7d939b8de6485ae2a64a7bce21182cd7991df6`.

| Repository | Where | What it is for | State |
|---|---|---|---|
| plasma-bigscreen-suite | `versions.toml`, `[libraries.bigscreen-ui]` (the pin itself); `docs/install.md` repeats the commit in its commands | The pin | On `main` (#29 merged), released in v0.6.0 |
| bigscreen-remote | `scripts/ci-ui-setup.sh` (`commit=`); the README names the short form `ef7d939` | CI builds the library for the `ui` job | In #24, not merged |
| bigscreen-bridge | `bigscreen-status/tests/build-bigscreen-ui.sh` (`commit=`), run by `bigscreen-status/tests/Dockerfile`; `bigscreen-status/README.md` names the short form `ef7d939` | The status screen's test image builds the library | In #35, not merged |
| couchside | `flatpak/io.github.shreyasajj.Couchside.yml`, module `bigscreen-ui` (`commit:`). This copy is shipped: the Flatpak bundles the library built from it | The application's bundled library | In #43, not merged |
| couchside | `tests/unit/test_flatpak_manifest.py` (`SUITE_PIN`), the value the manifest's commit is tested against | Keeps the manifest from drifting by accident; it is itself a copy and moves with the pin | In #43, not merged |
| filmmer | Submodule at `b5ad9c0` from the old URL: a different commit, the one known exception | Its own bundled or packaged library | D4 |

## Open owner decisions

| | Decision | State |
|---|---|---|
| D2 | Re-architect the Glance, Ambient and Assist settings windows so they could use the library | Open. Recommendation: no, leave them. The three windows are three copies of one design (`Settings.qml` in each repository); sharing those copied files is the better task, and a separate one that the library does not help with |
| D4 | Flimmer's submodule: ask its upstream to move to the official URL and the suite's pin, or carry that in the fork | Open. Recommendation: ask upstream first |
| D5 | Remote Settings gains run-time dependencies it did not have (Kirigami, KColorScheme, the library; Qt 6.11) | Open. #24 implements it and cannot be merged without it |
| D6 | The felt changes, none visible in a picture. **Remote Settings (#24, draft):** (1) OK acts on release, not on press, on rows and Save, Space too; (2) a held OK or Back acts once; (3) Back during the 140 ms page fade is ignored, including the fade back after a save; (4) the mouse Back button goes back; (5) new, found by the reference migration: `Qt.Key_Select` now chooses a list row; before, rows took Return, Enter and Space only. **Bridge Status (#35, draft):** a held Back acts once; the mouse Back button folds, closes and cancels, on release. OK and Backspace are unchanged there. **Couchside (#43, draft):** a held Back acts once; the mouse Back button goes back, on release; Escape with Shift or Ctrl held goes back. **Stremio TV (#59, merged and released):** a held Back acts once; the mouse Back button goes back | Open for #24, #35 and #43. (5) was not on the list the owner was first told about, and neither was Couchside's third change; #24 asks for (5) to be confirmed. For Stremio TV the owner merged #59; hardware checks S1 and S2 are still open |
| Couchside test wheel | Pin the test wheel to the shipped Qt minor (`PySide6-Essentials>=6.11.3,<6.12`) and move wheel, runtime and BaseApp together later | Open: one reading of the owner's answer "This is update" to the pinning question. It is commit `0be4af3` of #43, which can be dropped by itself. The other readings #43 names: move the runtime to 6.12, or leave the wheel unpinned |
| Upstream | Whether anything in [BIGSCREEN_UI_UPSTREAM_OPPORTUNITIES.md](BIGSCREEN_UI_UPSTREAM_OPPORTUNITIES.md) is ever sent to KDE, in whose name and in what form | Open. Nothing has been sent: no issue, no merge request, no message |

Settled: D1 (the pinned library is installed system-wide on the test television; the suite only checks and advises; #29 is merged), D3 (the Couchside `BackHandler` pilot is approved; the wheel pin inside it is the row above), D7 (Stremio TV keeps "Exit Stremio TV?").

## Known limits

- **`doctor` cannot detect a patch-level Qt update for a `/usr` install without `BUILD-INFO`.** The system-wide install on the test television has no `BUILD-INFO`, so `doctor` knows it only as "built for 6.12", from the plugin's metadata. It would warn after an update from Qt 6.12 to 6.13 and not after one from 6.12.0 to 6.12.1. A private build made with the commands `doctor` prints does write `BUILD-INFO` and does not have this limit.
- **Copies of the pin are kept in step by hand** (table above).
- **`doctor` and `install` do not cover Couchside.** They read Remote's and Bridge's installed screen folders only, and could not see inside a Flatpak. Couchside's guard is its own message page and the test that loads the window inside the built Flatpak.
- **Look comparisons are offscreen drawings by the software renderer.** They prove the scene the program draws, not what the panel shows; shadows drawn by `MultiEffect` are absent before and after alike.
- **Held keys.** For the screens run by `qml6` (Remote Settings, Bridge Status), "a held OK or Back acts once" is read from the library's source and has no automated test. For Couchside it is measured with an auto-repeat event sent from Python, and for Stremio TV with one injected over DevTools. None of these is a real remote.

## Open items that are not components

| Item | Owner | State |
|---|---|---|
| System-wide install of the pinned library on the test television | Owner (needs root) | Installed on 10 December 2026 against Qt 6.12.0; to be repeated after each Qt update until neon packages the library. See "Known limits" for what `doctor` can and cannot notice about it |
| Wording in #29 about component pins | Done | #29 as merged says, in contracts section 13 and in the `versions.toml` comment, that a CI script or a Flatpak manifest may hold a copy of the commit, which must equal the pin |
| Contracts section 13 and Bridge Status's entry file | Owner; author of #35 | Section 13, merged with #29, says a screen's entry file "imports only `QtQuick` and `QtQuick.Window` and loads the rest with a `Loader`". #35 keeps `main.qml` a `QQC2.ApplicationWindow` that imports Qt Quick Controls and Kirigami, to keep the look. Before #35 is merged, either the contract is amended to allow this (in `docs/contracts.md` first, by the repository's rule) or #35 changes. Not changed in this pull request. Section 13 speaks of settings screens and does not cover Couchside |
| An automated check that the copies equal the pin | Not assigned | Not built. Proposed place: the suite's cross-repository tests. Couchside's unit test compares its manifest with a constant in the test file, which is a copy too |
| A check in the suite's cross-repository tests that no repository imports the private `org.kde.bigscreen` module | Not assigned | Not built. Possible once #35 is merged; until then Bridge Status on `main` still imports it |
| Sharing the three copied `Settings.qml` files of Glance, Ambient and Assist | Not assigned | Not started; a separate task from this migration (D2) |
| Held keys (auto-repeat) on `EnterKeyHandler` and `BackHandler` | | See "Known limits". Hardware check H4 is the evidence for `qml6` screens |
| ARM64 build and run | Whoever has the board | Not run |
| Whether a plugin built on one Qt minor loads on the next without a rebuild | Foundation, run 2 | Observed once (6.11.1 build under 6.12.0: loads, 5 of 5). The rule as implemented in #29: any difference is a warning to rebuild |
| Upstream proposals | Owner decides what, if anything, is sent | Listed in [BIGSCREEN_UI_UPSTREAM_OPPORTUNITIES.md](BIGSCREEN_UI_UPSTREAM_OPPORTUNITIES.md); nothing sent |
| Pictures branches: `ui-pictures/adopt-bigscreen-ui-settings` (bigscreen-remote), `ui-pictures/adopt-bigscreen-ui-status` (bigscreen-bridge), `ui-pictures/use-upstream-back-handler` (couchside), `look-proof/back-key-conventions` (stremio-tv) | Authors of the pull requests; owner | Pictures only, none for merging. To be deleted after review; the pull request descriptions link to them, so the links stop working then |
