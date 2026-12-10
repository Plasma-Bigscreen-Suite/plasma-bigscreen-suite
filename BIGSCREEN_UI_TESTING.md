# Bigscreen UI adoption: testing

What has to be shown for each migration step in [BIGSCREEN_UI_MIGRATION_PLAN.md](BIGSCREEN_UI_MIGRATION_PLAN.md), how, and which checks cannot be automated. It extends [TESTING_GAPS.md](TESTING_GAPS.md) and [HARDWARE_VALIDATION.md](HARDWARE_VALIDATION.md). Results are recorded in [BIGSCREEN_UI_MIGRATION_TRACKER.md](BIGSCREEN_UI_MIGRATION_TRACKER.md).

Three levels of evidence, never mixed in a report:

| Level | Meaning |
|---|---|
| **Automated** | Runs in CI, offscreen, without a session, on every pull request |
| **Offscreen on the television** | Run by hand on the test television under `QT_QPA_PLATFORM=offscreen` with a private home and bus. Proves the television's own Qt and library versions; does not prove a real display |
| **Hardware** | Needs the live Plasma Bigscreen session, the real remote control, and a person watching the screen. Marked H below. Cannot be claimed from CI |

## What exists today

| Repository | Tests of the screen | How they run |
|---|---|---|
| bigscreen-remote | `tests/qml/tst_textpage.qml`, 8 results | `scripts/test-ui.sh`: `qmltestrunner6` offscreen, software backend, private home, `dbus-run-session`; CI job `ui` |
| bigscreen-bridge | Six Qt Quick Test files under `bigscreen-status/tests/` against fixture JSON | `tests/run.sh`, `tests/Dockerfile` |
| bigscreen-remote | Pictures: `qml6 ui/Main.qml --page NAME --shot FILE` | By hand; not compared in CI |
| The library | None upstream | |

Not measured in this phase: the exact number of results in Bridge Status's six files on `origin/main` (they were read, not run).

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

Still not proven by a run: a held Return or Back (auto-repeat; read from the source: swallowed) and press-and-hold; anything in the live session.

## Regression list

Every adopted screen must show each row that applies to it. "Kind" is the level of evidence that is acceptable.

### Navigation and keys

| # | Behaviour | How | Kind |
|---|---|---|---|
| T1 | Initial focus: after the window opens, the expected item has active focus without any key press | Qt Quick Test: `tryVerify(item.activeFocus)` on the loaded screen | Automated |
| T2 | Up, Down, Left, Right move focus exactly as before, including at the ends (no wrap, or wrap, as before) | Qt Quick Test: `keyClick` then compare the focused item or index, per page | Automated |
| T3 | Return, Enter, `Qt.Key_Select` and Space (where accepted today) each activate the focused item once | Qt Quick Test with a `SignalSpy` or a counter on the row's `run` | Automated |
| T4 | A held OK (auto-repeat) activates once | `keyPress` followed by auto-repeat events (`keyPress(key, modifiers, delay)` with the repeat flag through a small C++ or Python helper, or `QTest`-level events where the repository already has them), then `keyRelease` | Automated |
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
| T20 | Module missing: the loader shows the message page, logs one line, and OK or Back closes it | Run the loader with an import path that lacks the module; `tryVerify` on the message item; in CI this job must not have the module installed | Automated |
| T21 | Module present but a type is missing (API drift): same message | A fixture directory with a `qmldir` for `org.kde.bigscreen.ui` that declares no types, first on the import path | Automated |
| T22 | Loading, empty and error states of the screen (daemon not running, no buttons, fixture with warnings) look and behave as before | Existing fixtures; pictures | Automated |
| T23 | The service starts, runs and passes its own tests on a system without Qt Quick, Kirigami or the module | Existing service CI job in a container without them; add an assertion that the module is absent | Automated |
| T24 | Install on a system without the module succeeds and prints the notice; `doctor` reports the WARNING with commands | Installer tests with a stub `qtpaths6` and an empty QML directory | Automated |
| T25 | Self-test of the screen exits 0 with the module and 1 without | Run both ways | Automated |

### Look

| # | Behaviour | How | Kind |
|---|---|---|---|
| T30 | Every page, before and after, same window size (1920x1080), same fixture data, same fonts | `--shot` pictures from the base commit and from the branch, taken in the same container | Automated |
| T31 | Comparison | Per-pixel difference; report the count of differing pixels and the largest channel difference per page. Target: zero. Anything else is listed in the pull request with both pictures and treated as a (c) item | Automated |
| T32 | Focused and unfocused state of each adopted type | Pictures with the highlight on the first, a middle and the last row | Automated |
| T33 | 1280x720 and 3840x2160 | Pictures at both sizes for one list page and one text page | Automated |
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
| 0 suite | T24; repository coverage stays 100% | Reader for the new table; `doctor` finding present, absent, too old, built for another Qt; a `versions.toml` without the table |
| 1 bigscreen-remote | T1 to T12 on the buttons list, a button page, the timing page, a choice page, a confirmation page and the text page; T20 to T25; T30 to T35; T40 | `tst_menupage.qml` (rows, OK variants, held OK, disabled row, highlight follows focus); `tst_navigation.qml` (push, Back pops once, Back at depth 1 quits, Back during a transition, mouse Back, focus after pop); `tst_missing_module.qml`; picture comparison script. `tst_textpage.qml` keeps its 8 results |
| 2 bigscreen-bridge | The six existing files unchanged in meaning; T5 to T9; T20, T21, T23; T30 to T34 for every fixture scenario with the first and a middle card focused | Additions to `tst_live_back` and `tst_update` for held Back, mouse Back and Backspace; missing-module test; picture comparison |
| 3 stremio-tv | Existing suite at 100% coverage; held Back acts once (also in `player.js` and `profiles.js`, which handle Back themselves); mouse Back (`mouseup`, button 3) goes back | Additions to `test/component/ui.test.js` |
| 4 couchside pilot | Existing suite with no skips, with the test wheel pinned to the shipped Qt minor; the 8 wheel-based QML test files still load `Shell.qml`; a Flatpak build that loads `Main.qml` with the bundled module; Back order unchanged (overlay, back, confirm exit) | One test of Back through `Main.qml` in the Flatpak job; assertions for the optional toast role and mouse Back if those are done |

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

## Running the tests

In a repository, with the module available:

```sh
# On the test television the module is in Qt's own QML directory: nothing to set.
# Elsewhere, or to test against the private build:
export QML_IMPORT_PATH=$HOME/src/bigscreen-suite/bsui-prefix/lib/x86_64-linux-gnu/qml

# bigscreen-remote
scripts/test-ui.sh

# bigscreen-bridge
bigscreen-status/tests/run.sh
```

Both wrappers already set a private `HOME` and `XDG_*`, `QT_QPA_PLATFORM=offscreen` and run under `dbus-run-session`. They need no display and touch no real configuration. On the test television, also prefix `nice`.

Pictures:

```sh
for page in buttons timing about; do
    QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software \
        qml6 ui/Main.qml -- --page "$page" --shot "$out/$page.png"
done
```

run once on the base commit and once on the branch (two worktrees), then compared. The page names, the comparison script and a complete worked example are in the implementer brief.

## Reporting

A pull request reports, for each list above: the command, the versions (`qml6 --version`, the library commit, the module's source: system or prefix), and the actual counts (passed, failed, skipped). "Not run" is written as such with the reason. Hardware checks are listed as pending until the owner has done them; a draft pull request is not marked ready before H1 to H6.
