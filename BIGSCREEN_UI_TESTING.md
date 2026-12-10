# Bigscreen UI adoption: testing

What has to be shown for each migration step in [BIGSCREEN_UI_MIGRATION_PLAN.md](BIGSCREEN_UI_MIGRATION_PLAN.md), how, and which checks cannot be automated. It extends [TESTING_GAPS.md](TESTING_GAPS.md) and [HARDWARE_VALIDATION.md](HARDWARE_VALIDATION.md). Results are recorded in [BIGSCREEN_UI_MIGRATION_TRACKER.md](BIGSCREEN_UI_MIGRATION_TRACKER.md).

Three levels of evidence, never mixed in a report:

| Level | Meaning |
|---|---|
| **Automated** | Runs in CI, offscreen, without a session, on every pull request |
| **Offscreen on the television** | Run by hand on the test television under `QT_QPA_PLATFORM=offscreen` with a private home and bus. Proves the television's own Qt and library versions; does not prove a real display |
| **Hardware** | Needs the live Plasma Bigscreen session, the real remote control, and a person watching the screen. Marked H below. Cannot be claimed from CI |

## What exists today

On each repository's `main`:

| Repository | Tests of the screen | How they run |
|---|---|---|
| bigscreen-remote | `tests/qml/tst_textpage.qml`, 8 results | `scripts/test-ui.sh`: `qmltestrunner6` offscreen, software backend, private home, `dbus-run-session`; CI job `ui` |
| bigscreen-bridge | Six Qt Quick Test files under `bigscreen-status/tests/` against fixture JSON | `tests/run.sh`, `tests/Dockerfile` |
| bigscreen-remote | Pictures: `qml6 ui/Main.qml --page NAME --shot FILE` | By hand; not compared in CI |
| The library | None upstream | |

Not measured in this phase: the exact number of results in Bridge Status's six files on `origin/main` (they were read, not run).

In draft pull requests, open, not merged, awaiting owner review (10 December 2026; counts as their authors reported them, not re-run for this document; the tracker has the full results):

| Pull request | Tests added | Reported result |
|---|---|---|
| plasma-bigscreen-suite #29 (step 0) | `tests/component/test_suite_bigscreen_ui.py`, 16 tests; unit tests for the `versions.toml` reader | 723 passed, coverage 100%, on the test television; CI green |
| bigscreen-remote #24 (step 1) | `tests/qml` (`tst_menupage`, `tst_navigation`, `tst_textpage` with 9 results), `tests/qml-missing`, `tests/qml-integration`; `scripts/test-ui.sh`, `test-ui-integration.sh`, `ui-shots.sh` | 46, 9 and 5 passed, none failed or skipped, on the television (Qt 6.12.0, system install and private prefix) and in CI on Fedora 45 (Qt 6.11.2) |
| stremio-tv #59 (step 3) | Additions to `test/component/ui.test.js` | Unit 83 of 83, component 479 of 479 on a build host; integration and the 100% gate in CI, green |

## What the first implementation pull requests showed about testing

These change the lists below. Each is marked there with the pull request it came from.

1. **Qt Quick Test cannot send auto-repeat key events** (remote #24). T4 as first written ("Automated") cannot be done with it. Held OK and held Back remain read from the library's source; hardware check H4 is the evidence. A test that presses a key twice is not a held-key test and must not be reported as one. Stremio TV's web tests can simulate a held key (two Playwright `keyboard.down` calls, the second carrying `repeat`), and a Python test in the Couchside pilot may be able to send an auto-repeat event; neither says anything about the library's handlers in a `qml6` screen.
2. **Qt Quick Test sends keys only to its own window** (remote #24). The message page of a real entry file lives in a second window and cannot be given keys in place. Remote's test loads the real `Main.qml`, checks the page is shown, focused and logged, then moves the page into the test window and sends the keys there.
3. **Wait for what the screen does later** (remote #24). Remote's `MenuPage` sets its current row with `Qt.callLater`: a key sent before that is lost, so tests wait for the row to have active focus. Back during the fade of a pop is swallowed, including the pop a page makes itself after a save, so tests wait for the stack view's `busy` to be false before the next key.
4. **Pictures prove start-up pages only** (remote #24). The 13 pages `--page` reaches were identical at three sizes, 39 of 39. Pictures of pages reached by keys, 22 of them, were not deterministic from run to run in either version (1 to 2 brightness levels on some runs, the base commit included): no difference was found beyond that noise, and they are not proven identical. They are left to H6.
5. **A new key can start to work** (remote #24). T3 asserted that each OK key "where accepted today" acts once. Adoption also made Select act on rows that did not take it before. T3 now compares before and after, key by key.
6. **Ubuntu 24.04 cannot run an adopted screen's tests** (remote #24): Qt 6.4. Remote's CI job moved to `fedora:45`, pinned by digest, builds the library at the pin with `scripts/ci-ui-setup.sh`, and needs `plasma-workspace` for `Backend.qml`.
7. **The message page does not cover the entry file's own imports** (remote #24): `Main.qml` keeps `Backend`, so a missing `org.kde.plasma.workspace.dbus` still fails the whole window. T20 tests a missing library, not that.
8. **`doctor` was tested against fixtures and once, read-only, against the television's real `/usr`** (suite #29). No real Qt upgrade has been observed.

## What run 1 proved about the library

On the test television before its update (Qt 6.11.1, KDE Frameworks 6.31.0), offscreen, with a private home and bus. Historical; run 2 repeated it on the updated system with the same results (next section).

| Check | Result |
|---|---|
| A file importing the module, module not on the import path | Fails to load: `module "org.kde.bigscreen.ui" is not installed` |
| The same with `QML_IMPORT_PATH` set, and with `qml6 -I` | Loads; `Units` values readable |
| Return on a focused `ButtonDelegate` | `clicked` once |
| Down inside a column with `KeyNavigationGroup.orientation: Qt.Vertical` | Focus moves to the next delegate; a disabled-for-focus `TextDelegate` is skipped |
| Return on a focused `SwitchDelegate` | Toggles |
| Escape, then `Qt.Key_Back`, with a `BackHandler` on the enclosing scope | `activated` once each |
| Escape with a `Dialog` open | Dialog closes; the outer handler is not called |
| `ApplicationWindow`, `QuitDialog`, `ColorSchemeDelegate` under `qml6` | Load with `ReferenceError: i18nd is not defined` and empty texts |

5 Qt Quick Test results passed, 0 failed (`qmltestrunner6 -input tst_import.qml`).

## What run 2 proved (the tested set)

On the test television after its update: Qt 6.12.0, KDE Frameworks 6.32.0, library `ef7d939`, offscreen with a private home and bus, against the system install in `/usr` and again against the private prefix. Everything in the table above was repeated with the same results (5 of 5). In addition, `tst_patterns.qml` (kept with the implementer brief): 14 of 14 passed against each copy.

| Check | Result |
|---|---|
| Initial focus on the first row of a look-preserving `ButtonDelegate` list inside a `StackView` page | Passed |
| Return, Enter: one activation each | Passed |
| Space and `Qt.Key_Select` with no handler of the screen's own | One activation each (Qt's own button handling). A local Select handler would make it two |
| Click activates and focuses the row; the list follows when the row sets `currentIndex` on press | Passed |
| Escape pops a pushed page, outer handler silent; Back at depth 1 calls the outer handler once | Passed |
| Back during a transition | Swallowed |
| Mouse Back button | Pops once |
| Replaced transitions (140 ms fade in, no exit) | Work |
| Picture of a `ButtonDelegate` with replaced `background` and `contentItem` against the same drawing from plain items, unhighlighted and highlighted | Equal |
| Default `Accessible.name` and role of that row in an offscreen run | Empty and none: set them explicitly (T40) |
| `Loader` on a file importing an absent module; entry file with a shadow `qmldir` | `Loader.Error`; message page shown and logged |
| A plugin built for Qt 6.11.1 under Qt 6.12.0 | Loads, 5 of 5; one observation |

Three things about the tools, found in this run: the offscreen platform always uses Qt Quick's software backend, so "default backend" pictures there are the same bytes (T34 needs a real GPU session to mean anything); Qt Quick Test's `grabImage()` crops at the item's own `x` and `y` under that backend, so items to compare must be direct children of the test's root, on whole pixels; a picture grabbed from a window's content item lacks the window's `color`.

Still not proven by a run: a held Return or Back (auto-repeat; read from the source: swallowed) and press-and-hold; anything in the live session. The reference migration did not change this: Qt Quick Test cannot send auto-repeat events (remote #24).

## Regression list

Every adopted screen must show each row that applies to it. "Kind" is the level of evidence that is acceptable.

### Navigation and keys

| # | Behaviour | How | Kind |
|---|---|---|---|
| T1 | Initial focus: after the window opens, the expected item has active focus without any key press | Qt Quick Test: `tryVerify(item.activeFocus)` on the loaded screen | Automated |
| T2 | Up, Down, Left, Right move focus exactly as before, including at the ends (no wrap, or wrap, as before) | Qt Quick Test: `keyClick` then compare the focused item or index, per page | Automated |
| T3 | Return, Enter, `Qt.Key_Select` and Space each activate the focused item once. For each adopted item, record which of the four it took before: one that starts to work is a felt change to list for the owner, as Select on Remote's rows was (remote #24) | Qt Quick Test with a `SignalSpy` or a counter on the row's `run` | Automated |
| T4 | A held OK (auto-repeat) activates once; a held Back goes back once | Not possible in Qt Quick Test, which cannot send auto-repeat events (remote #24). Report "Not run" with that reason unless the repository has a C++ or Python harness that can construct the event | Hardware (H4) for `qml6` screens; automated only where such a harness exists |
| T5 | Back and Escape leave the current level once: pop a page, fold a card, cancel a question | Qt Quick Test: `keyClick(Qt.Key_Escape)`, `keyClick(Qt.Key_Back)`; compare stack depth or state | Automated |
| T6 | Back on the first level quits (the screen calls its quit hook once) | Test harness replaces the quit action with a counter | Automated |
| T7 | Keys upstream's handlers do not cover keep working where they do today, exactly once: `Qt.Key_Backspace` in Bridge Status; `Qt.Key_Select` everywhere (on adopted buttons through Qt itself, so with no local handler left) | Qt Quick Test | Automated; Select also H1, because the live session's platform theme decides Qt's button-press keys |
| T8 | The mouse Back button acts as Back | `mouseClick(item, x, y, Qt.BackButton)` | Automated |
| T9 | Back with a question or overlay open answers that, not the page behind | Qt Quick Test (Bridge `tst_update`) | Automated |
| T10 | Focus after an overlay, question or pushed page closes returns to the item that opened it | Qt Quick Test: remember the focused item, open, close, compare | Automated |
| T11 | Text entry: typing, the on-screen keyboard's Enter, Back leaving the field without saving | Existing `tst_textpage` results, unchanged in meaning | Automated |
| T12 | Pointer: a click on a row activates it and moves the highlight; hover does not steal focus from the remote | Qt Quick Test `mouseClick`, `mouseMove` | Automated |

### Failure, loading and states

| # | Behaviour | How | Kind |
|---|---|---|---|
| T20 | Module missing: the loader shows the message page, logs one line, and OK or Back closes it | A fixture directory with a `qmldir` for `org.kde.bigscreen.ui` that declares no types, first on the import path; it hides a real module wherever it is installed, so the job may have the module. `tryVerify` on the message item. The page's keys are sent after moving the page into the test window (remote #24) | Automated |
| T21 | Module present but a type is missing (API drift): same message | The same fixture: one test covers T20 and T21 (remote #24) | Automated |
| T22 | Loading, empty and error states of the screen (daemon not running, no buttons, fixture with warnings) look and behave as before | Existing fixtures; pictures | Automated |
| T23 | The service starts, runs and passes its own tests on a system without Qt Quick, Kirigami or the module | Existing service CI job in a container without them; add an assertion that the module is absent | Automated |
| T24 | Install on a system without the module succeeds and prints the notice; `doctor` reports the WARNING with commands | Installer tests with a stub `qtpaths6` and an empty QML directory. In #29: also a fake plugin carrying Qt's metadata note, fake shared libraries, and fake component installers that put screen QML where the real ones do | Automated |
| T25 | Self-test of the screen exits 0 with the module and 1 without | Run both ways: `qml6 <entry file> -- --self-test`, the second time with the shadow fixture | Automated |

### Look

| # | Behaviour | How | Kind |
|---|---|---|---|
| T30 | Every page, before and after, same window size (1920x1080), same fixture data, same fonts | `--shot` pictures from the base commit and from the branch, taken on the same machine. Run by hand with a script (Remote: `scripts/ui-shots.sh`), not in CI | Offscreen, by script |
| T31 | Comparison | Per-pixel difference; report the count of differing pixels and the largest channel difference per page. Target: zero. Anything else is listed in the pull request with both pictures and treated as a (c) item. "Identical" may be claimed only for pages reached by a start-up switch. For pages reached by keys, first compare the base with itself to measure the harness's noise, report the result as unproven, and list the pages under H6 (remote #24) | Offscreen, by script |
| T32 | Focused and unfocused state of each adopted type | Pictures with the highlight on the first, a middle and the last row. In Remote these are reached by keys, so they fall under the limit in T31 unless a start-up switch selects the row (`--page button:NAME:ROW` does for one page) | Offscreen, by script |
| T33 | 1280x720 and 3840x2160 | Pictures at both sizes for every start-up page (remote #24 did all 13, not one list page and one text page) | Offscreen, by script |
| T34 | The GPU backend draws what the software backend draws | Offscreen runs are always software. Needs a real or virtual GPU session; otherwise H6 covers it | Hardware unless CI has a GPU session |
| T35 | Long labels and a right-to-left locale do not overlap or clip differently from before | Pictures with a long-text fixture; `LANGUAGE=ar` for mirroring | Automated |

Pictures are taken offscreen. That proves the scene the program draws, not what a television shows: overscan, scaling by the compositor, colour and the real GPU are hardware checks.

### Assistive technology

| # | Behaviour | How | Kind |
|---|---|---|---|
| T40 | Each adopted row and button exposes a role (button or list item) and a name equal to its visible title. Qt fills these in by itself only while an assistive technology is active, so the screen sets `Accessible.role` and `Accessible.name` explicitly | Qt Quick Test reading `Accessible.role` and `Accessible.name` | Automated |
| T41 | A screen reader announces focus changes | Orca in the live session | Hardware (H8) |

## Per step

| Step | Must pass | New tests to write |
|---|---|---|
| 0 suite | T24; repository coverage stays 100% | Reader for the new table; `doctor` finding present, absent, too old, built for another Qt; a `versions.toml` without the table. **As done in #29 (draft):** 16 component tests (headless and unadopted installs not affected; missing; present and fitting; prefix wins; built for another Qt in the prefix, in `/usr` and at patch level through `BUILD-INFO`; unreadable plugin metadata not guessed; other version or commit; KDE Frameworks missing or old; Qt old; no `qtpaths6`; rolled-back release; no pin; uninstall keeps the prefix) and unit tests for the reader |
| 1 bigscreen-remote | T1 to T12 on the buttons list, a button page, the timing page, a choice page, a confirmation page and the text page; T20 to T25; T30 to T35; T40 | `tst_menupage.qml` (rows, OK variants, held OK, disabled row, highlight follows focus); `tst_navigation.qml` (push, Back pops once, Back at depth 1 quits, Back during a transition, mouse Back, focus after pop); `tst_missing_module.qml`; picture comparison script. `tst_textpage.qml` keeps its 8 results. **As done in #24 (draft):** all of those except held OK (T4, not possible); `tst_textpage.qml` has 9 results, one added; in addition an integration flow through the real `Backend.qml` and settings service, and a self-test. Passed: T1 to T3, T5 to T12, T20, T21, T23, T25, T40; T30 to T33 identical for start-up pages. Not run: T4, T34, T35 |
| 2 bigscreen-bridge | The six existing files unchanged in meaning; T5 to T9; T20, T21, T23; T30 to T34 for every fixture scenario with the first and a middle card focused | Additions to `tst_live_back` and `tst_update` for mouse Back and Backspace; missing-module test; picture comparison. Held Back cannot be added (T4). The fixture switch can start on a given card, so focused-card pictures can be start-up pictures. Check the test image's Qt first |
| 3 stremio-tv | Existing suite at 100% coverage; held Back acts once (in `nav.js` and in `player.js`, which handles Back itself; `profiles.js` hands Back on to `Nav` and needed no change); mouse Back (`mouseup`, button 3) goes back through the key path | Additions to `test/component/ui.test.js`. **As done in #59 (draft):** a held Back on a detail page goes back one screen and does not open the exit prompt; a `mouseup` from button 0 is left alone; from button 3 it is prevented and goes back one screen; in the player a held Back hides the controls and stays in the player |
| 4 couchside pilot | Existing suite with no skips, with the test wheel pinned to the shipped Qt minor; the 8 wheel-based QML test files still load `Shell.qml`; a Flatpak build that loads `Main.qml` with the bundled module, failing and not skipping when the import fails; Back order unchanged (overlay, back, confirm exit) | One test of Back through `Main.qml` in the Flatpak job, with a held Back if a Python-built auto-repeat event works there; assertions for the optional toast role and mouse Back if those are done |

## Hardware and live-session checks

None of these can be done by an automated job or claimed from one. Each is done by a person on the television with the released or locally installed build, and recorded with the date, the component version, and the Qt, KDE Frameworks and library versions.

| # | Check | Steps | Pass |
|---|---|---|---|
| H1 | Remote control OK | On each adopted screen, press OK on a row with the television's own remote (CEC) and with the air-mouse remote | One activation per press; no double activation; no missed press |
| H2 | Remote control Back | Back from three levels deep, one press at a time, then on the first page | One level per press; the screen closes from the first page; the launcher has focus again |
| H3 | Fast Back | Press Back twice quickly during a page change | Ends two levels up or one, never stuck; no key reaches the launcher behind |
| H4 | Held keys | Hold Down through a long list; hold OK on a row; hold Back | List scrolls as before; one activation; one level |
| H5 | Air-mouse | Move the pointer over rows, click one, press the mouse Back button | Click activates; Back goes back; remote keys still work afterwards |
| H6 | Look on the panel | Compare each page with a photograph or screen capture taken before the change, at the television's real resolution and scale | No difference the owner can see; anything seen is a (c) item |
| H7 | Module missing on the real session | Temporarily point the screen at an empty import path (an environment variable in a test launcher, not by removing the system module) | Message page readable from the sofa; OK closes it; remote keys, bridge and Home Assistant unaffected |
| H8 | Screen reader | With Orca running, move through a list | Row titles are spoken |
| H9 | On-screen keyboard | Open a text page, type with the remote, save, and cancel | As before the change |
| H10 | After a system update | After a Qt or Plasma update on the television, open each adopted screen | Opens, or shows the message page and `doctor` names the rebuild |

H7 must not be done by removing or renaming files in `/usr` on the owner's television.

All ten are pending for Remote Settings (bigscreen-remote #24); the tracker lists what each means there. Three have grown since they were written (remote #24): H1 also has to look for keys that newly act on a row, Select in particular, and for a double action if the live platform theme lists more button-press keys than the offscreen platform; H4 is now the only evidence there will be for held keys; H6 has to cover the pages reached by keys, which the pictures did not prove, and H3 a Back pressed straight after a save.

### Stremio TV (web interface)

Stremio TV adopts no library, so H1 to H10 do not describe it. Two checks from stremio-tv #59 need the television and a person; both are pending:

| # | Check | Steps | Pass |
|---|---|---|---|
| S1 | Held Back on the physical remote | Hold Back on a detail page; hold Back in the player with the controls shown | One screen back and no exit prompt; the controls hide and the player stays. This depends on the remote's held key arriving with `repeat` set |
| S2 | Mouse Back button through Qt WebEngine | Press the air-mouse's Back button on a page, in the player and with a modal open | Goes back one level each time, exactly as the remote's Back does. This depends on Qt WebEngine delivering button 3 to the page as `mouseup`, which was not verified |

## Running the tests

In a repository, with the module available:

```sh
# On the test television the module is in Qt's own QML directory: nothing to set.
# Elsewhere, or to test against the private build:
export QML_IMPORT_PATH=$HOME/src/bigscreen-suite/bsui-prefix/lib/x86_64-linux-gnu/qml

# bigscreen-remote (with #24: component tests, missing-module tests and the self-test)
sh scripts/test-ui.sh
# bigscreen-remote (with #24: keys through the real backend to the real settings service; needs
# org.kde.plasma.workspace.dbus and PYTHON with dbus-next and the package)
sh scripts/test-ui-integration.sh

# bigscreen-bridge
bigscreen-status/tests/run.sh
```

The wrappers set a private `HOME` and `XDG_*`, `QT_QPA_PLATFORM=offscreen` and run under `dbus-run-session`. They need no display and touch no real configuration. On the test television, also prefix `nice`. Remote's send the network nowhere (`http_proxy` and `https_proxy` at a closed local port), because the About page asks for the newest release.

Pictures:

```sh
for page in buttons timing about; do
    QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software \
        qml6 ui/Main.qml -- --page "$page" --shot "$out/$page.png"
done
```

run once on the base commit and once on the branch (two worktrees), then compared. The page names, the comparison script and a complete worked example are in the implementer brief. With #24, Remote has a script for it, which serves the example configuration from the real settings service on a private bus and can draw another checkout's `ui/`:

```sh
sh scripts/ui-shots.sh OUT [WIDTHxHEIGHT] [UI_DIR]     # 13 pages; default 1920x1080, this checkout's ui/
```

## Reporting

A pull request reports, for each list above: the command, the versions (`qml6 --version`, the library commit, the module's source: system or prefix), and the actual counts (passed, failed, skipped). "Not run" is written as such with the reason. Hardware checks are listed as pending until the owner has done them; a draft pull request is not marked ready before H1 to H6. A felt change that is not on the agreed list goes at the top of the description, with a request to confirm it. A failure on the test television that is not the change's own is shown to fail the same way on the base commit. The tracker is filled in centrally from these descriptions; a status there reads "draft PR open, not merged, awaiting owner review" until the owner has reviewed and the hardware checks are recorded.
