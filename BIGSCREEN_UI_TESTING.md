# Bigscreen UI adoption: testing

What has to be shown for each migration step in [BIGSCREEN_UI_MIGRATION_PLAN.md](BIGSCREEN_UI_MIGRATION_PLAN.md), how, and which checks cannot be automated. It extends [TESTING_GAPS.md](TESTING_GAPS.md) and [HARDWARE_VALIDATION.md](HARDWARE_VALIDATION.md). Results are recorded in [BIGSCREEN_UI_MIGRATION_TRACKER.md](BIGSCREEN_UI_MIGRATION_TRACKER.md).

Four levels of evidence, never mixed in a report:

| Level | Meaning |
|---|---|
| **Automated** | Runs in CI, offscreen, without a session, on every pull request. Committed to the repository |
| **Offscreen on the television** | Run by hand on the test television under `QT_QPA_PLATFORM=offscreen` with a private home and bus. Proves the television's own Qt and library versions; does not prove a real display |
| **In the session, not committed** | Run while a pull request is prepared, by a scratch harness that is kept out of every repository. The method, the commands and the result are written in the pull request, which is where the proof lives. The before-and-after look comparison is always of this kind (see "How the look comparison is run") |
| **Hardware** | Needs the live Plasma Bigscreen session, the real remote control, and a person watching the screen. Marked H below. Cannot be claimed from CI |

## What exists today

On each repository's `main`:

| Repository | Tests of the screen | How they run |
|---|---|---|
| bigscreen-remote | `tests/qml/tst_textpage.qml`, 8 results | `scripts/test-ui.sh`: `qmltestrunner6` offscreen, software backend, private home, `dbus-run-session`; CI job `ui` |
| bigscreen-bridge | Six Qt Quick Test files under `bigscreen-status/tests/` against fixture JSON | `tests/run.sh`, `tests/Dockerfile` |
| bigscreen-remote | Pictures: `qml6 ui/Main.qml --page NAME --shot FILE` | By hand; not compared in CI |
| The library | None upstream | |

The six Bridge Status files give 36 results on `origin/main` at `2922097` (9, 3, 12, 3, 3 and 6), as run for bigscreen-bridge #35.

The implementation pull requests, on 11 December 2026 (UTC). Counts are as their authors reported them and were not re-run for this document; the tracker has the full results.

| Pull request | State | Tests added | Reported result |
|---|---|---|---|
| plasma-bigscreen-suite #29 (step 0) | Merged, released in v0.6.0 | `tests/component/test_suite_bigscreen_ui.py`, 16 tests; unit tests for the `versions.toml` reader; `tests/integration/test_bigscreen_ui.py`, which runs the released command end to end | 727 passed, coverage 100%, on the test television; CI green |
| bigscreen-remote #24 (step 1) | Draft | `tests/qml` (`tst_menupage`, `tst_navigation`, `tst_textpage` with 10 results), `tests/qml-missing`, `tests/qml-integration`; `scripts/test-ui.sh`, `test-ui-integration.sh`, `ui-shots.sh` | 48, 9 and 7 passed, none failed or skipped, on the television (Qt 6.12.0, system install) and in CI on Fedora 45 (Qt 6.11.2) |
| bigscreen-bridge #35 (step 2) | Draft | Additions to `tst_live`, `tst_live_back`, `tst_update`; new `qml-missing/tst_missing_module`, `qml-integration/tst_bridge_flow` (the screen against the bridge's own code); installer, `run.sh` and `launch.sh` checks | 44 results in the six original files, 4 and 6 in the two new ones, all passed on the television (Qt 6.12.0); 1,023 Python tests passed; CI green |
| stremio-tv #59 (step 3) | Merged, released in v0.10.5 | Additions to `test/component/ui.test.js` and `test/integration/native.test.js`; `hold()` and `mouseBack()` in `test/lib/cdp-page.js` | Unit 83 of 83, component 487 of 487 on a build host; integration 160 of 160 and the 100% gate in CI |
| couchside #43 (step 4) | Draft | `tests/real_library/back_keys.py` (run in Couchside's runtime and inside the built Flatpak), `test_entry_qml.py`, `test_shell_back_qml.py`, additions to `test_app.py`, `test_flatpak.py`, `test_shell_qml.py`; unit tests for the manifest and the test wheel | Unit 576, component 413, integration 176 passed, none skipped, in CI; 30 of 30 with the real library |

## What the implementation pull requests showed about testing

These change the lists below. Each is marked there with the pull request it came from.

1. **Qt Quick Test cannot send auto-repeat key events** (remote #24). T4 as first written ("Automated") cannot be done with it. For the screens run by `qml6` (Remote Settings, Bridge Status), held OK and held Back remain read from the library's source; hardware check H4 is the evidence. A test that presses a key twice is not a held-key test and must not be reported as one.
2. **A Python test can send one** (couchside #43): `QCoreApplication.sendEvent(window, QKeyEvent(QEvent.KeyPress, key, Qt.NoModifier, "", True))`, where the last argument is the auto-repeat flag. Both the old window `Shortcut` and `BackHandler` receive it, which is how Couchside's held-Back change was measured before and after. Stremio TV's tests simulate a held key in the page (Playwright's repeated `keyboard.down` at the component level; a second key-down with `autoRepeat` over DevTools at the integration level, with a check that the page really sees `event.repeat`). **None of these equals a real remote**: they do not pass through the remote's driver or, for Stremio TV, through Qt's own key delivery. H4 and S1 stay.
3. **Qt Quick Test sends keys only to its own window** (remote #24). The message page of a real entry file lives in a second window and cannot be given keys in place. Remote's test loads the real `Main.qml`, checks the page is shown, focused and logged, then moves the page into the test window and sends the keys there.
4. **Wait for what the screen does later** (remote #24). Remote's `MenuPage` sets its current row with `Qt.callLater`: a key sent before that is lost, so tests wait for the row to have active focus. Back during the fade of a pop is swallowed, including the pop a page makes itself after a save, so tests wait for the stack view's `busy` to be false before the next key.
5. **Pictures of states reached by keys can be proven identical, once the harness is deterministic** (remote #24, corrected). The first version of #24 proved only the 13 start-up pages and reported the 22 key-driven pages as unproven, because base against base differed. The causes were then found and removed, and all 38 states are identical at three sizes. The earlier statement here, "pictures prove start-up pages only", is withdrawn. What stays true: a comparison counts only after the base has been compared with itself and shown zero differing pixels.
6. **The look comparison finds what key tests cannot** (bridge #35). It caught a real difference: a reader started later moved the first live window by 10 pixels at 3840x2160. It was fixed in the product.
7. **A new key can start to work** (remote #24). T3 asserted that each OK key "where accepted today" acts once. Adoption also made Select act on rows that did not take it before. T3 now compares before and after, key by key. Couchside's before-and-after key table found one more of this kind: Escape with Shift or Ctrl held (couchside #43).
8. **Ubuntu 24.04 cannot run an adopted screen's tests** (remote #24): Qt 6.4. Remote's CI job moved to `fedora:45`, pinned by digest, builds the library at the pin with `scripts/ci-ui-setup.sh`, and needs `plasma-workspace` for `Backend.qml`. Bridge's test image is KDE neon's, with Qt 6.12, and did not have the problem (bridge #35).
9. **The message page does not cover the entry file's own imports** (remote #24): `Main.qml` keeps `Backend`, so a missing `org.kde.plasma.workspace.dbus` still fails the whole window. Bridge's `main.qml` keeps Qt Quick Controls and Kirigami in the same way (bridge #35). T20 tests a missing library, not that.
10. **A shadow `qmldir` does not hide an attached type, and an attached type the library lacks compiles silently** (bridge #35, couchside #43). A fixture module that contains only a `module` line makes a type used directly (`BigscreenUI.DelegateBackground {}`) unknown, so a file that uses one fails to load. It does not make a file fail that uses the library only through an attached property (`BigscreenUI.BackHandler.onActivated`): in Bridge that file compiled without error, and under Qt 6.11's import rules in Couchside the attached type still resolved from the real module installed behind the fixture. A missing-module test therefore needs one of: a fixture module that is a real module without the type (Couchside: "Non-existent attached object"), a plugin built for another Qt, or an entry file that compiles, before loading, a file that uses a type directly (Bridge compiles `components/Card.qml` as well as `App.qml`).
11. **A `Loader` cannot host a `Window`** (couchside #43). Since Qt 6.7 a `Window` created by a `Loader` inside a window-less item is never shown. An entry file whose loaded part is itself a window creates it with `Qt.createComponent` and `createObject`.
12. **`grabToImage` does not work on the content item of a `QQC2.ApplicationWindow`** (bridge #35): "item has no QML engine". Bridge's `--shot` grabs a background `Rectangle` in the window's colour that holds the page and the message.
13. **`doctor` was tested against fixtures and once, read-only, against the television's real `/usr`** (suite #29). No real Qt upgrade has been observed.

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

Three things about the tools, found in this run: the offscreen platform always uses Qt Quick's software backend, so "default backend" pictures there are the same bytes (T34 needs a real GPU session to mean anything); Qt Quick Test's `grabImage()` crops at the item's own `x` and `y` under that backend, so items to compare must be direct children of the test's root, on whole pixels; a picture grabbed from a window's content item lacks the window's `color`. Later work added two: `grabImage()` of a window reads the software renderer's backing store and can return stale pixels, where `grabToImage()` of an item renders afresh (remote #24); and the content item of a `QQC2.ApplicationWindow` cannot be grabbed with `grabToImage` at all (bridge #35).

Still not proven by a run for `qml6` screens: a held Return or Back (auto-repeat; read from the source: swallowed) and press-and-hold; anything in the live session. Qt Quick Test cannot send auto-repeat events (remote #24). Couchside's Python tests can, and measured that `BackHandler` swallows a held Back (couchside #43).

## Regression list

Every adopted screen must show each row that applies to it. "Kind" is the level of evidence that is acceptable.

### Navigation and keys

| # | Behaviour | How | Kind |
|---|---|---|---|
| T1 | Initial focus: after the window opens, the expected item has active focus without any key press | Qt Quick Test: `tryVerify(item.activeFocus)` on the loaded screen | Automated |
| T2 | Up, Down, Left, Right move focus exactly as before, including at the ends (no wrap, or wrap, as before) | Qt Quick Test: `keyClick` then compare the focused item or index, per page | Automated |
| T3 | Return, Enter, `Qt.Key_Select` and Space each activate the focused item once. For each adopted item, record which of the four it took before: one that starts to work is a felt change to list for the owner, as Select on Remote's rows was (remote #24) | Qt Quick Test with a `SignalSpy` or a counter on the row's `run` | Automated |
| T4 | A held OK (auto-repeat) activates once; a held Back goes back once | Not possible in Qt Quick Test, which cannot send auto-repeat events (remote #24, bridge #35): report "Not run" with that reason. Possible where the test is Python (`QCoreApplication.sendEvent` with a `QKeyEvent` whose auto-repeat flag is set; couchside #43) or drives a web page (stremio #59). An event built by a test is not what a real remote sends | Hardware (H4) for `qml6` screens; automated where such a harness exists, and H4 or S1 in addition |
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
| T20 | Module missing: the entry file shows the message page, logs one line, and OK or Back closes it | A fixture directory with a `qmldir` for `org.kde.bigscreen.ui` that declares no types, first on the import path; the job may have the real module. `tryVerify` on the message item. The page's keys are sent after moving the page into the test window (remote #24). **This fixture works only when a loaded file uses a library type directly.** A file that uses the library only through an attached type is not made to fail by it (bridge #35, couchside #43; item 10 above): use a module that lacks the type, or have the entry file compile such a file up front | Automated |
| T21 | Module present but a type is missing, or the plugin does not fit this Qt: same message | For Remote the T20 fixture covers both (remote #24). Couchside tests the two real failure modes separately: a module without `BackHandler`, and a module whose plugin was built for another Qt (couchside #43) | Automated |
| T22 | Loading, empty and error states of the screen (daemon not running, no buttons, fixture with warnings) look and behave as before | Existing fixtures; pictures | Automated |
| T23 | The service starts, runs and passes its own tests on a system without Qt Quick, Kirigami or the module | Existing service CI job in a container without them; add an assertion that the module is absent | Automated |
| T24 | Install on a system without the module succeeds and prints the notice; `doctor` reports the WARNING with commands | Installer tests with a stub `qtpaths6` and an empty QML directory. In #29: also a fake plugin carrying Qt's metadata note, fake shared libraries, and fake component installers that put screen QML where the real ones do | Automated |
| T25 | Self-test of the screen exits 0 with the module and 1 without | Run both ways: `qml6 <entry file> -- --self-test`, the second time with the shadow fixture | Automated |

### Look

| # | Behaviour | How | Kind |
|---|---|---|---|
| T30 | Every page and state, before and after, same window size, same fixture data, same fonts | Pictures from the base commit and from the branch, taken on the same machine in the same run by a scratch harness. In the session, not committed, not in CI | In the session |
| T31 | Comparison | Per pixel, with no tolerance and no masked region. **First the base against the base**: until that gives zero differing pixels the harness is noisy and base against branch proves nothing. Find each cause of noise and remove it; do not tolerate it. Then base against branch; target zero. Report both as counts of identical pictures. Anything else is listed in the pull request with both pictures and treated as a (c) item | In the session |
| T32 | Focused and unfocused state of each adopted type | Pictures with the highlight on the first, a middle and the last row, and of each state of a changed control. Reach states through start-up switches where the screen has them; states reached by keys are acceptable once base against base is zero (remote #24, corrected) | In the session |
| T33 | 1280x720, 1920x1080 and 3840x2160 | Every state at all three sizes. Remote #24, bridge #35 and couchside #43 did this; several causes of noise, and the one real difference, showed only at 3840x2160. Stremio TV's check was at 1920x1080 only | In the session |
| T34 | The GPU backend draws what the software backend draws | Offscreen runs are always software. Needs a real or virtual GPU session; otherwise H6 covers it | Hardware unless CI has a GPU session |
| T35 | Long labels and a right-to-left locale do not overlap or clip differently from before | Pictures with a long-text fixture; `LANGUAGE=ar` for mirroring. Not run by any pull request so far | In the session |

Pictures are taken offscreen. That proves the scene the program draws, not what a television shows: overscan, scaling by the compositor, colour and the real GPU are hardware checks.

### How the look comparison is run

**The owner's rule: the proof lives in each pull request, and the harness is not committed anywhere.** A look comparison is run in the session that prepares the pull request. Its method, its commands, the base commit, the result and links to the pictures go into the pull request's description; the pictures go on a pictures-only branch that is deleted after review. The harness, its hooks and the baseline pictures stay outside every repository. **There is no permanent look job in CI and none is planned.** Tests are committed only where a changed part had no component or integration coverage; each pull request lists, change by change, its component test, its integration test and its look check.

What this means for a maintainer: a later change to an adopted screen is not guarded by a stored picture. Whoever makes it repeats the comparison against the commit before their change, with a harness of their own, and reports it the same way.

What each pull request compared:

| Pull request | States x sizes | Base against base | Base against branch |
|---|---|---|---|
| bigscreen-remote #24 | 38 x 3 (13 start-up pages, 22 pages reached by keys, row and Save states) | 342 of 342 identical (three base runs, each pair) | 342 of 342 identical (against each base run) |
| bigscreen-bridge #35 | 83 x 3 = 249 pictures | 0 differing pixels | 0 differing pixels |
| couchside #43 | 32 x 3 = 96 pictures, in two tiers (the real window in the Flatpak runtime; `Shell.qml` alone under the wheel) | 96 of 96 identical in each tier | 96 of 96 identical in each tier |
| stremio-tv #59 | 10 screens at 1920x1080 only; the player overlay not compared | identical | identical |

No tolerance and no mask was used in any of them.

**Causes of noise found, and the remedy for each.** All were in the harness or the tools, none in a product. A new harness should expect them.

| Cause | How it showed | Remedy |
|---|---|---|
| FreeType's glyph cache keeps a glyph as it was first drawn and reuses it at other sub-pixel offsets, and QML types load in a different order from run to run | Text differing glyph by glyph, by up to 20 of 255 on glyph edges, in a few pictures per run | `QT_NO_FT_CACHE=1` for both trees. A fixed hash seed, a longer wait, the basic render loop and turning off the QML disk cache did not help (bridge #35, couchside #43) |
| The software renderer repaints only the regions that changed, so an edge at a fractional position can keep pixels from an earlier frame | One row, or one or two pixels, at 3840x2160; a page "1 to 2 levels darker" after a fade when the window's backing store was grabbed | Change the window's width by 1 pixel and back before each grab, which repaints everything (bridge #35, couchside #43); or render the item afresh with `grabToImage()` instead of grabbing the window (remote #24) |
| Clocks, tickers and countdowns | Ages, "Updated ... ago", a pairing countdown, a one-second timer and a 15-second bar | Stop the ticker and pin the screen's clock to one instant (bridge #35); stop the animation and set its values (remote #24); freeze the wall clock with libfaketime while leaving the monotonic clock running, so `Date.now()` stands still and Qt's timers still run (couchside #43) |
| A singleton's state carried from one test window to the next | The next window laid out with the previous size's scale: a 4-pixel shift | Reset the singleton before each window, as a fresh process would start (bridge #35). A real screen runs one window per process |
| A property written from Python does not break its QML binding | A value set to stop an animation became true again, and a card drifted by 1 pixel | Assign it from QML, which replaces the binding (couchside #43) |
| The text cursor's blink | A cursor present in one picture and absent in the other | Restart the blink just before the grab so the cursor is always shown (remote #24), or hide the caret (stremio #59) |
| Scroll animations, including a `ListView`'s own, which is not an `Animation` object and is invisible to a check for running animations | Lists caught mid-scroll or at a different end position when keys were sent faster than frames: 20.6 pixels apart at 3840x2160 | Send one key at a time; after each, wait for the layout and until every list's `contentY`, `originY` and `contentHeight` have stayed the same for three checks 30 ms apart (remote #24). Wait longer than the longest one-off animation after every action (couchside #43) |
| A fixed wait before the grab | A slow first start caught a page mid-scroll (`scripts/ui-shots.sh` waits 2.5 s) | Wait for the state, not for a time (remote #24) |
| One screen's leftovers in the next, in a web page | An unfinished colour change on an icon: 1,580 pixels | A fresh page load for each screen (stremio #59) |

### Assistive technology

| # | Behaviour | How | Kind |
|---|---|---|---|
| T40 | Each adopted row and button exposes a role (button or list item) and a name equal to its visible title. Qt fills these in by itself only while an assistive technology is active, so the screen sets `Accessible.role` and `Accessible.name` explicitly | Qt Quick Test reading `Accessible.role` and `Accessible.name` | Automated |
| T41 | A screen reader announces focus changes | Orca in the live session | Hardware (H8) |

## Per step

| Step | Must pass | New tests to write |
|---|---|---|
| 0 suite | T24; repository coverage stays 100% | Reader for the new table; `doctor` finding present, absent, too old, built for another Qt; a `versions.toml` without the table. **As done in #29 (merged):** 16 component tests (headless and unadopted installs not affected; missing; present and fitting; prefix wins; built for another Qt in the prefix, in `/usr` and at patch level through `BUILD-INFO`; unreadable plugin metadata not guessed; other version or commit; KDE Frameworks missing or old; Qt old; no `qtpaths6`; rolled-back release; no pin; uninstall keeps the prefix), unit tests for the reader, and an integration test that runs the released command for the cases "missing", "built for another Qt" and "uninstall keeps the prefix". A comparison of the program's whole output with `main`'s was run in the session and not committed |
| 1 bigscreen-remote | T1 to T12 on the buttons list, a button page, the timing page, a choice page, a confirmation page and the text page; T20 to T25; T30 to T35; T40 | `tst_menupage.qml` (rows, OK variants, held OK, disabled row, highlight follows focus); `tst_navigation.qml` (push, Back pops once, Back at depth 1 quits, Back during a transition, mouse Back, focus after pop); `tst_missing_module.qml`; picture comparison. `tst_textpage.qml` keeps its 8 results. **As done in #24 (draft):** all of those except held OK (T4, not possible); `tst_textpage.qml` has 10 results, two added; in addition integration flows through the real `Backend.qml` and settings service, a check of the launcher with and without a private build, and a self-test. Passed: T1 to T3, T5 to T12, T20, T21, T23, T25, T40; T30 to T33 identical for all 38 states at three sizes. Not run: T4, T34, T35 |
| 2 bigscreen-bridge | The six existing files unchanged in meaning; T5 to T9; T20, T21, T23; T30 to T34 for every fixture scenario with the first and a middle card focused | Additions to `tst_live_back` and `tst_update` for mouse Back and Backspace; missing-module test; picture comparison. Held Back cannot be added (T4). **As done in #35 (draft):** those additions, and to `tst_live`; `qml-missing/tst_missing_module`; `qml-integration/tst_bridge_flow`, the first test that drives the screen against the bridge's own code; installer, `run.sh` and `launch.sh` checks; a self-test. The six original files went from 36 results to 44. T30 to T33 identical for 83 states at three sizes, every card focused in turn. Not run: T4, T34, T35 |
| 3 stremio-tv | Existing suite at 100% coverage; held Back acts once (in `nav.js` and in `player.js`, which handles Back itself; `profiles.js` hands Back on to `Nav` and needed no change); mouse Back (`mouseup`, button 3) goes back through the key path | Additions to `test/component/ui.test.js`. **As done in #59 (merged):** at the component level and, new, at the integration level against the real program: a held Back on a detail page goes back one screen and does not open the exit prompt; over the full-screen trailer it closes the trailer and goes no further; in the player it hides the controls, or ends a scrub, and stays in the player; a `mouseup` from another button is left alone; from button 3 it is prevented and goes back one screen, and in the player does what Back does |
| 4 couchside pilot | Existing suite with no skips; the 8 wheel-based QML test files still load `Shell.qml`; a Flatpak build that loads the window with the bundled module, failing and not skipping when the import fails; Back order unchanged (overlay, back, confirm exit) | One test of Back through the real window in the Flatpak job, with a held Back if a Python-built auto-repeat event works there. **As done in #43 (draft):** `tests/real_library/back_keys.py` (25 key cases including held Back and mouse Back, 4 entry checks, 1 unfit module), run in Couchside's runtime and inside the built Flatpak; `test_entry_qml.py` for the new entry file and message page; `test_shell_back_qml.py` and `test_shell_qml.py` for the `backShortcut` switch; `test_app.py` for a missing window part; unit tests for the manifest module and, in the separate commit, the wheel range. T30 to T33 identical for 32 states at three sizes in two tiers |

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

All ten are pending for Remote Settings (bigscreen-remote #24); the tracker lists what each means there. Three have grown since they were written (remote #24): H1 also has to look for keys that newly act on a row, Select in particular, and for a double action if the live platform theme lists more button-press keys than the offscreen platform; H4 is the only evidence there will be for held keys in a `qml6` screen; H3 has to include a Back pressed straight after a save. H6 no longer has to make up for unproven pictures, but it is still the only check of the panel and of the GPU renderer.

**Bridge Status (#35) and Couchside (#43) each list ten hardware checks of their own and number them H1 to H10 in their descriptions. Those numbers do not match the table above.** The tracker reproduces both lists and, for Bridge Status, gives the nearest check here. All are pending. They add checks this table does not have: Backspace on a keyboard and the installer's warning (Bridge); Back while the on-screen keyboard is open, Back after switching applications, and installing the CI-built Flatpak as an update (Couchside).

### Stremio TV (web interface)

Stremio TV adopts no library, so H1 to H10 do not describe it. Two checks from stremio-tv #59 need the television and a person. #59 is merged and released; both are still pending:

| # | Check | Steps | Pass |
|---|---|---|---|
| S1 | Held Back on the physical remote | Hold Back on a detail page; hold Back in the player with the controls shown | One screen back and no exit prompt; the controls hide and the player stays. This depends on the remote's held key arriving with `repeat` set |
| S2 | A real mouse Back button through Qt WebEngine | Press the air-mouse's Back button on a page, in the player and with a modal open | Goes back one level each time, exactly as the remote's Back does. This depends on Qt WebEngine delivering button 3 to the page as `mouseup`, which was not verified: the tests inject the button over DevTools |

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

# bigscreen-bridge (with #35: the six key-test files, the missing-module test, the flow against the
# bridge's own code, the self-test and --shot)
bigscreen-status/tests/run.sh
```

The wrappers set a private `HOME` and `XDG_*`, `QT_QPA_PLATFORM=offscreen` and run under `dbus-run-session`. They need no display and touch no real configuration. On the test television, also prefix `nice`. Remote's send the network nowhere (`http_proxy` and `https_proxy` at a closed local port), because the About page asks for the newest release.

Pictures. An entry file's own switch takes one picture:

```sh
for page in buttons timing about; do
    QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software \
        qml6 ui/Main.qml -- --page "$page" --shot "$out/$page.png"
done
```

With #24, Remote has a script that does this for its 13 start-up pages, serving the example configuration from the real settings service on a private bus:

```sh
sh scripts/ui-shots.sh OUT [WIDTHxHEIGHT] [UI_DIR]     # 13 pages; default 1920x1080, this checkout's ui/
```

These are for looking at a page, and for a first check. **They are not the look comparison.** `--shot` runs on the real clock and after a fixed wait, which is two of the causes of noise listed above; #24 found `ui-shots.sh` catching a page mid-scroll on a slow start. The comparison that a pull request reports is made by a harness written for the purpose and not committed ("How the look comparison is run").

## Reporting

A pull request reports, for each list above: the command, the versions (`qml6 --version`, the library commit, the module's source: system or prefix), and the actual counts (passed, failed, skipped). "Not run" is written as such with the reason. For the look comparison it reports the base commit, the number of states and sizes, the base-against-base result and the base-against-branch result, each cause of noise that had to be removed, and where the pictures are; the harness itself is not committed. It lists every change with its component test, its integration test and its look check. Hardware checks are listed as pending until the owner has done them; a draft pull request is not marked ready before H1 to H6. A felt change that is not on the agreed list goes at the top of the description, with a request to confirm it. A failure on the test television that is not the change's own is shown to fail the same way on the base commit. The tracker is filled in centrally from these descriptions; a status there reads "draft PR open, not merged, awaiting owner review" until the owner has merged it, and "hardware checks pending" until those are recorded.
