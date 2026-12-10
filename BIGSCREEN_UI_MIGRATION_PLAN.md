# Bigscreen UI adoption: migration plan

The order of work for moving the suite's Qt Quick screens onto KDE's Bigscreen UI library (`org.kde.bigscreen.ui`), what each step contains, and what the owner has to decide. Facts about the library are in [BIGSCREEN_UI_AUDIT.md](BIGSCREEN_UI_AUDIT.md); the per-file decisions are in [BIGSCREEN_UI_COMPONENT_MATRIX.md](BIGSCREEN_UI_COMPONENT_MATRIX.md); how the library reaches a television is in [BIGSCREEN_UI_DEPENDENCIES.md](BIGSCREEN_UI_DEPENDENCIES.md); the tests each step must pass are in [BIGSCREEN_UI_TESTING.md](BIGSCREEN_UI_TESTING.md); progress is in [BIGSCREEN_UI_MIGRATION_TRACKER.md](BIGSCREEN_UI_MIGRATION_TRACKER.md); what could go back to KDE is in [BIGSCREEN_UI_UPSTREAM_OPPORTUNITIES.md](BIGSCREEN_UI_UPSTREAM_OPPORTUNITIES.md). This continues [UPSTREAM_REUSE.md](UPSTREAM_REUSE.md) and item 4 of [MAINTAINABILITY_ROADMAP.md](MAINTAINABILITY_ROADMAP.md).

## State of the work, 10 December 2026

Steps 0, 1 and 3 have draft pull requests: plasma-bigscreen-suite #29, bigscreen-remote #24 and stremio-tv #59. All three are open, not merged and awaiting the owner's review; no hardware check has been done. Steps 2 and 4 are in progress without a pull request. The tracker has the results.

This plan was written before that work. Where an implementation pull request found that the plan was wrong or incomplete, the text below has been corrected and the correction is marked with the pull request it came from, for example "(found in remote #24)". Unmarked text is the original plan. The pull requests are the evidence: their results are as their authors reported them and were not re-run for this revision.

## The rule: the screens keep their look

The owner's instruction for this migration: **"Try to keep the UI the same as much as possible, I really love how all the UI looks right now."**

This is not a restyle. The library is adopted for what it does (Back, OK, focus movement, roles for assistive technology, dialog life cycle), not for how it draws. For every place where an upstream type would look different from today's screen, the change picks one of:

- **(a)** use the upstream type and set its `background`, `contentItem`, sizes, insets, fonts and transitions so the result looks as it does today;
- **(b)** keep the suite's own component, with the technical reason written in the matrix;
- **(c)** accept a small visible change, which is then listed for the owner with a picture from before and one from after, and is not merged until the owner agrees.

(a) and (b) are the default. No step in this plan contains a (c) item. If a picture comparison in a pull request shows a difference nobody planned, that pull request records it as a (c) item and waits.

What this means in practice:

- Upstream colours, sizes, shadows, margins, edge fades and animations are never taken by default. Each adopted type's visual properties are set explicitly.
- Upstream types whose look cannot be overridden without rewriting them (`ListView` and `GridView` margins and fades, `Page`'s title, `Dialog`'s pop-up over a dimmed page, `NavigationBar`, `Toast`) are not adopted where they would show.
- Every implementation pull request carries pictures of each touched page from before and after, taken unattended with the same window size, and states the comparison result.

## What is and is not gained

Stated plainly, because the look-preservation rule limits it:

| Gained | Not gained |
|---|---|
| One tested implementation of Back (Escape, the remote's Back key, the mouse Back button; nearest handler first; once per press) instead of a `Keys.onPressed` block per screen | Less drawing code: the suite's backgrounds and content items stay |
| One implementation of OK on buttons and rows (acts on release, once, with press-and-hold available) | A shared look with other Bigscreen applications |
| Rows that are real buttons (Qt's button base type), with a role and name for assistive technology set on them, where they are plain items today | Removal of the duplicated settings window in Glance, Ambient and Assist (decision D2) |
| Bridge Status stops importing the shell's private `org.kde.bigscreen` module, which has no compatibility promise and which the shell is expected to replace | Anything for the passive overlays, the screensaver, Couchside's screens, Stremio TV or VacuumTube |
| A known, pinned, documented dependency with a check in `doctor` | |

Removed custom code is small, and the screens do not get shorter. Measured in the reference migration (found in remote #24): about 24 lines of custom key and pointer handling went from Remote Settings, and its QML grew by 90 lines overall (1,192 to 1,282 for the files the change touched; 1,283 to 1,373 with the untouched `Backend.qml`). The loader, the message page and the self-test add about 60 lines, the look-preserving delegate's geometry about 20, and 13 lines pass the window's unit, colours and backend on to the pages so that no page had to change. An earlier version of this paragraph expected "tens of lines per screen" to be removed and left the impression of a net saving; there is none. Every later screen pays the loader and message page too. The reason to do it is the shared convention and the private-module exit, not line count. If the owner judges that too little, stopping after step 2 is a coherent end state.

## Order

| Step | Repository | What | Size | Depends on |
|---|---|---|---|---|
| 0 | plasma-bigscreen-suite | The pin in `versions.toml`; the `doctor` findings; the install-time notice; `uninstall` keeps the private prefix; these documents. Draft PR #29 open, not merged, awaiting owner review | S | Owner decision D1 |
| 1 | bigscreen-remote | **Reference migration**: Remote Settings. Draft PR #24 open, not merged, awaiting owner review | M | 0 (not strictly: #24 works without #29, but then the suite says nothing about a missing library) |
| 2 | bigscreen-bridge | Bridge Status: leave the private module, adopt Back. In progress | M | To merge: 1 reviewed and validated on the television |
| 3 | stremio-tv | Two Back conventions (held Back acts once, mouse Back goes back) in `ui/js/nav.js` and `ui/js/player.js`; no library, no QML. Draft PR #59 open, not merged, awaiting owner review | S | none |
| 4 | couchside | Pilot approved by the owner: `BackHandler` only, attached from `Main.qml`; the library as a pinned module in the Flatpak manifest; the test wheel pinned to the shipped Qt minor. Optional convention items without an import (toast role, mouse Back). In progress | S | To merge: 1 and 2 validated first |
| 5 | plasma-assist, plasma-glance, plasma-ambient | Settings windows | L each | D2; not started without it |
| n/a | VacuumTube | Nothing to migrate: the fork adds no interface of its own | | |
| n/a | filmmer | Already uses the library; pin alignment is D4 | | |

Each step is one draft pull request per repository. Nothing is merged by the implementer. As first written, each step was to be reviewed and validated before the next started; steps 2 and 4 were in fact started while step 1 was still awaiting review. The dependency is therefore stated as a condition on merging: what the owner's review and the hardware checks change in step 1 has to be carried into steps 2 and 4 before they merge.

### Why Remote Settings is the reference

- It is focus-driven already (a stack of `FocusScope` pages), which is the model the library is written for. Nothing has to be re-architected.
- It is small (five QML files, 1,283 lines) and exercises the four things every later step needs: a stack with Back, a list of activatable rows, a button, a text field that is kept.
- It runs as `qml6 Main.qml`, a separate process from the daemon, so a missing module cannot affect the remote control itself.
- It already has unattended pictures (`--page`, `--shot`) and a Qt Quick Test job, so before and after can be compared from the first commit.
- It has its own look (not Kirigami's), so it is the honest test of rule (a): if `ButtonDelegate` cannot be made to look exactly like today's row there, the approach fails early and cheaply.
- It does not yet use Kirigami, so it also proves the "module missing" screen on a system where nothing else pulled the dependency in.

Bridge Status is second because its risk is different and smaller: it already looks like upstream (it uses the shell's `DelegateBackground`), so the work is swapping one import for the public one and adopting `BackHandler`, under six existing test files.

## Step 0: suite

In `plasma-bigscreen-suite`:

1. Add `[libraries.bigscreen-ui]` to `versions.toml` as shown in the dependencies document. `versions.load()` ignores unknown top-level tables today; add a reader and a unit test, and a test that a `versions.toml` without the table still loads.
2. `doctor`: findings at WARNING level, as specified in the dependencies document, only for components whose installed release needs the module.
3. `install`: print the findings after installing.
4. Contracts: add a short section to `docs/contracts.md` stating the rule "a screen that needs the module is a separate process, shows a message when it is missing, and no service depends on it", so the contract kit can cite it later.
5. Coverage stays at 100% (repository rule).

This step changes no screen.

As built in #29 (draft, not merged), with the corrections it made to this plan (found in suite #29):

- **How a screen declares the need.** Not "a key in the component's record", as point 2 first said. A release declares it by its installed screen QML containing `import org.kde.bigscreen.ui`. The suite reads `~/.local/share/bigscreen-remote/ui/` and `~/.local/share/bigscreen-bridge/releases/<release>/bigscreen-status/`. A release without the import, an older one or one rolled back, gets no finding. The consequence: those two install locations are now an interface (contracts section 13 in #29); if a component moves its screen's files the warning goes quiet.
- **The table's shape.** `minimum = { qt, kf }` and `tested = { qt, kf, plasma_bigscreen, architectures }` under `[libraries.bigscreen-ui]`, beside `url`, `commit` and `version`; not flat `qt` and `kf` keys.
- **Five findings, not one**: the module is not installed; the copy was built for another Qt than the one running; it is another version or commit than the pin; KDE Frameworks parts are missing or older than 6.14; Qt is older than 6.11. All are warnings with the commands, none fails or skips anything.
- **The Qt rule is one rule**: any difference between the Qt a copy was built for and the Qt running is a warning to rebuild. The earlier documents said both that the plugin runs on later Qt and that it must be rebuilt on any change.
- **`BUILD-INFO`.** The commands printed for the private prefix write `BUILD-INFO` with the commit and the full Qt version. Without it only major.minor is known, from the plugin's ELF note, and a patch update of Qt cannot be seen.
- **Where `doctor` looks**: the private prefix and Qt's QML directory. Not `QML_IMPORT_PATH` in its own environment.
- **`uninstall`.** The private prefix lies inside the suite's data folder, which `uninstall` deleted whole. #29 makes `uninstall` keep the prefix and say how to remove it. This was not in the plan at all.
- **Package names** in the printed commands are KDE neon's: `kf6-kcolorscheme`, `kf6-kconfig`, `kf6-kcoreaddons`, `kf6-ki18n`, `kf6-kirigami`.
- Results as reported in #29: 723 tests passed, coverage 100% of 4,286 statements, on the test television; details in the tracker.

## Step 1: bigscreen-remote (reference)

Branch `ui/adopt-bigscreen-ui-settings`. Files under `ui/`:

| File | Change |
|---|---|
| `Main.qml` | Becomes the loader: imports `QtQuick` and `QtQuick.Window` only, keeps the window, the palette, `u`, the `--shot` handling and `Backend`, gains `--self-test`, and loads `App.qml`. On `Loader.Error` shows the "Remote Settings cannot open" page, drawn with the app's own `Page.qml` (Qt Quick only). Because `Backend` stays here, a system without `org.kde.plasma.workspace.dbus` still gets no window at all, as before the change, and not the message page (found in remote #24) |
| `App.qml` (new) | Today's content of `Main.qml`. `QQC2.StackView` becomes `BigscreenUI.StackView` with the six transitions set to today's (140 ms fade in, no exit). A `BigscreenUI.BackHandler` on the item around the view quits when the view is at depth 1. The `--page` start-up stays on its 700 ms timer, here: the backend's state arrives asynchronously, so the page cannot be pushed when the component completes (found in remote #24) |
| `Page.qml` | The `Keys.onPressed` block for Escape and Back goes. Frame, title, badge and hint footer unchanged |
| `MenuPage.qml` | The row delegate's root becomes `BigscreenUI.ButtonDelegate` with today's card as `background` and today's row content as `contentItem`, today's heights; insets and paddings 0 except the top ones, which are the section caption's height. The `Keys` handlers for Return, Enter and Space go and none is added: Space and `Qt.Key_Select` come from Qt's button base type (measured). The row sets `list.currentIndex` when pressed. The plain `ListView` stays. Found in remote #24: `containmentMask: background` is needed, or the caption becomes clickable; disabled rows stay focusable, with the half opacity applied to both `background` and `contentItem`; and **Select on a row is new behaviour**, because rows took Return, Enter and Space only (decision D6) |
| `TextPage.qml` | "Save" becomes `BigscreenUI.Button` with today's `background` and `contentItem`; the Return, Enter and Select handlers go (a Select handler beside Qt's own would click twice). The `QQC2.TextField` stays. Found in remote #24: the paddings that keep the label in place are Qt Basic's 6/6/8/8, not 0 |
| `Backend.qml` | Unchanged |
| Capture page ("Add a button") | No change and no `BackHandler`. There is no key grab in QML: the daemon's router takes the remote's next key, so Back never reaches Qt while the page listens (found in remote #24) |
| `scripts/test-ui.sh`, `tests/qml/` | Import path for the module; new tests listed in the testing document. As built: `tests/qml`, `tests/qml-missing`, `tests/qml-integration`, and the scripts `test-ui-integration.sh`, `ui-shots.sh`, `ci-ui-setup.sh` |
| `install.sh`, the settings launcher | `install.sh` warns, without failing, when the module is in none of Qt's QML directory, `QML_IMPORT_PATH` or the private prefix; the launcher puts the private prefix first on `QML_IMPORT_PATH` when it holds the module |
| CI job `ui` | Found in remote #24: `ubuntu:24.04` has Qt 6.4 and cannot run the tests. The job moved to `fedora:45` pinned by digest (Qt 6.11.2, KDE Frameworks 6.30). `scripts/ci-ui-setup.sh` builds the library at the pin on every run (about one minute; the shared workflow has no cache) and installs `plasma-workspace`, which `Backend.qml` needs. A distribution image that packages the library was not tried. The script names the commit: see "The pin" in the dependencies document for what that means for "one pin" |

Expected visible change: none. Felt changes, five, all awaiting the owner's sign-off (D6): OK acts on release; a held OK or Back acts once; the mouse Back button works; Back pressed during the 140 ms page fade is ignored, including the fade back after a save; and, found in remote #24, Select now chooses a list row.

Exit criteria: the testing document's list for step 1 passes in CI; before and after pictures match; the owner has tried it on the television with the real remote (hardware checks H1 to H6) and agreed.

Where step 1 stands against those criteria (as reported in #24; details in the tracker): CI is green. Pictures of the 13 pages reachable at start-up are identical at three sizes, 39 of 39; there was never a stated tolerance and none is needed for those. The 22 pictures of pages reachable only by keys are not proven identical, because the harness that takes them is not deterministic from run to run in either version; they go to H6. T4 (held keys), T34 and T35 were not run. No hardware check has been done.

## Step 2: bigscreen-bridge

Branch `ui/adopt-bigscreen-ui-status`. Files under `bigscreen-status/`:

| File | Change |
|---|---|
| `main.qml` | Split into loader and `App.qml` as in step 1. `BackHandler` on the page scope replaces the Escape and Back keys; `Qt.Key_Backspace` keeps a `Keys` handler. Open design point from step 1: today's `main.qml` is a `QQC2.ApplicationWindow` that imports Kirigami, and an entry file that imports Kirigami cannot show the message page when Kirigami is the missing part. The pull request settles which imports stay in the entry file and says what happens when each is missing |
| `components/Card.qml` | `import org.kde.bigscreen as Bigscreen` becomes `import org.kde.bigscreen.ui as BigscreenUI`; `DelegateBackground` from there. Nothing else |
| `components/UpdateSection.qml` | `BackHandler` enabled while the question is open replaces its Escape and Back keys; Backspace stays |
| `run.sh`, `tests/run.sh`, `tests/Dockerfile`, `README.md` | Import path; the requirement changes from "plasma-bigscreen's QML module" to "Bigscreen UI" |

Not in this step: labels (deferred), pills, tiles, the list, the card's OK handling. Reasons are in the matrix. Because the card keeps its own OK handling, the felt changes here are fewer than Remote's: a held Back acts once and the mouse Back button goes back; nothing about OK or Select changes.

Carried over from step 1 (found in remote #24): the test image's Qt must be 6.11 or newer, to be checked before anything else; held-Back tests cannot be written in Qt Quick Test; the launcher starts the screen through `systemd-run`, so the private prefix has to be passed to the unit explicitly; the installed location `releases/<release>/bigscreen-status` is what the suite's `doctor` reads; expect the screen to grow, not shrink.

Expected visible change: none (the background file is the same drawing; to be confirmed by pictures of every fixture scenario).

After this step no suite repository imports `org.kde.bigscreen`. A check in the suite's cross-repository tests (`tests/cross`) can then forbid that import.

## Step 3: stremio-tv, conventions only

Stremio TV's interface is a web page in Qt WebEngine; a QML library cannot be used from it, and it keeps its web interface. Two of upstream's Back conventions are followed, neither visible: a held Back acts once (before, each auto-repeat was a new press and could walk the whole stack to the exit question), and the mouse Back button goes back on release. Both are in stremio-tv #59, branch `ui/back-key-conventions`: draft PR open, not merged, awaiting owner review. Tests are in the same change (`test/component/ui.test.js`; the repository gates on 100% coverage).

What #59 found (found in stremio #59):

- `ui/js/nav.js`: the Back branch of `onKeyDown` returns on `e.repeat`, as planned.
- `ui/js/player.js` had real held-Back bugs: a held Back hid the controls and then closed the player. Fixed by widening the one existing repeat check from OK to OK and Back.
- `ui/js/profiles.js` needed no change, though this plan said to check it: its PIN prompt hands Back on to `Nav`.
- The mouse Back button is not wired to the back handler directly, as first sketched. `mouseup` with button 3 is passed through the same `onKeyDown` path as the remote's Back key, so the player, the full-screen trailer and modals handle it as they handle the key.
- Two things need the television and a person: whether the physical remote's held Back arrives with `repeat` set, and whether Qt WebEngine delivers mouse button 3 to the page at all.

Deliberately kept different from upstream: the quit question reads "Exit Stremio TV?" with an "Exit" button, where upstream's `QuitDialog` says "Quit ...?". **The owner likes the present wording; it stays.** Also kept: activation on key down, the application's own accent colour and type sizes.

VacuumTube: nothing to do.

## Step 4: couchside pilot (approved)

The owner approved a pilot that uses only upstream's non-visual `BackHandler`, attached from `Main.qml`. Couchside otherwise keeps its own components and its own look; that is the evaluation's conclusion and this plan's.

- **Only `Main.qml` imports the library.** `Shell.qml` and everything under it stay free of Kirigami and of the library, so the 8 test files that load the QML with the PyPI wheel keep loading it. The consequence, stated in the evaluation: the production Back path through `Main.qml` is then not the one those tests exercise, so the pilot adds a test that runs in the Flatpak.
- **The library is a module in Couchside's Flatpak manifest**, pinned to the suite's commit (`ef7d939b8de6485ae2a64a7bce21182cd7991df6`), built in `org.kde.Sdk//6.11`. Couchside ships on `org.kde.Platform//6.11` with `io.qt.PySide.BaseApp//6.11` (Qt 6.11.3, PySide6 6.11.3); a system-wide install in the television's `/usr` does not reach inside the Flatpak. The evaluation built and loaded it there. The bundle carries the LGPL text and names the source.
- **`i18nd`.** Under Python there is no `KLocalizedContext`, so upstream types that call `i18nd` log `ReferenceError: i18nd is not defined`. In Couchside's runtime that was triggered only by `BigscreenUI.ApplicationWindow` (through its quit dialog). `BackHandler` calls no translation function; the pilot does not use `ApplicationWindow` and is not affected.
- **Wheel and system Qt do not mix.** A Kirigami or Bigscreen UI built for one Qt fails to load under a PyPI PySide6 wheel by default (measured with wheels 6.11.1, 6.11.3 and 6.12.1; undefined private symbols). This is why the import stays in `Main.qml`.
- **Test wheel.** Couchside's tests install `PySide6-Essentials>=6.8`, which resolves to 6.12.1, while the shipped Flatpak runs Qt 6.11.3. Asked whether to pin the test wheel to the shipped minor, the owner answered "This is update". The coordinator reads that as: fix the mismatch. The plan is therefore to pin the test wheel to the shipped minor (6.11.x) and to move wheel, runtime and BaseApp together when a 6.12 KDE runtime and PySide BaseApp exist on Flathub (they do not on 10 December 2026). **This is a reading of the owner's answer, to be confirmed in the pull request.**
- Back order stays overlay, back, confirm exit. No visible change.
- **Carried over from steps 0 and 1.** The manifest's commit is a copy of the suite's pin and moves with it. The suite's `doctor` (#29) reads only Remote's and Bridge's screens and says nothing about applications, so the Flatpak test that loads `Main.qml` with the bundled module is the only guard. Expected felt changes, to be listed for the owner before they are found by use: a held Back acts once, and the mouse Back button starts to go back. Unlike Qt Quick Test, a Python test may be able to send an auto-repeat key event; if so, the pilot gives the first automated evidence for held keys.

Optional, without any import, and not urgent (the evaluation lists nothing as implement-now for Couchside): `Toast.qml` could take `Accessible.role: Accessible.AlertMessage`, and `Shell.qml` could treat the mouse Back button as Back, after a look at what the owner's air-mouse sends. With the pilot, mouse Back arrives through `BackHandler` in production anyway.

## Step 5: the three settings windows (needs D2)

Not planned for implementation. The three windows are driven by C++ controllers that receive every key; QML only draws. The library is focus-driven. Adopting it for behaviour means:

- moving navigation, Back and OK from tested C++ (913, 1,724 and 1,195 lines with 908, 2,623 and 1,773 lines of tests) into QML, against each repository's "no logic in QML" rule;
- raising the floor from "Qt 6.8, no KDE Frameworks" to "Qt 6.11, Kirigami, KColorScheme" for Glance and Ambient, whose releases are built with a Qt 6.8.3 SDK, and from Qt 6.4 for Assist's overlay;
- making the settings window of a service that draws over video depend on a module that may be absent.

Adopting it only as drawing gains nothing and risks the look. The recommendation is to leave them, and to treat their duplication (three copies of one design) as a separate suite matter. If D2 is answered "yes", Assist's is first, because `plasma-assist-settings` is already its own program with a `--self-test`.

## Shared patterns

Agreed once, used in every step. The implementer brief has the code.

| Matter | Pattern |
|---|---|
| Import | `import org.kde.bigscreen.ui as BigscreenUI`, only in files below the loader |
| Back | `BigscreenUI.BackHandler` on the scope that owns the decision; the deepest enabled handler under the focused item wins. No `Keys.onEscapePressed`, no `Keys.onBackPressed`, no window `Shortcut` for Back in adopted screens |
| Keys upstream's handlers do not cover | `Qt.Key_Select` (OK on some remotes) and Space are clicked by Qt's button base type on every adopted `Button` and delegate: add no handler for them (it would click twice), and assert "Select activates once" in tests. `Qt.Key_Backspace` keeps a one-line `Keys.onPressed` where a screen accepts it today |
| OK | From `ButtonDelegate` or `Button` (their `EnterKeyHandler`). Screens connect `onClicked` only |
| Initial focus | The screen sets it explicitly: the page pushed on the stack gets `forceActiveFocus()` from the stack's `onCurrentItemChanged`, as today. Nothing relies on `focus: true` alone at window level |
| Lists and grids | Qt's `ListView` and `GridView` with the screen's own highlight policy; rows are `ButtonDelegate`s. Upstream's `ListView` and `GridView` are not used where their margins and fade would show |
| Dialogs | None are introduced. Full-page confirmations and pickers stay. If one is ever needed, `BigscreenUI.Dialog` with the caller restoring focus on `closed` (upstream does not) |
| Window | Qt's `Window` or `QQC2.ApplicationWindow`, never `BigscreenUI.ApplicationWindow` in a screen run by `qml6` (it needs a KDE C++ host for its quit dialog and may write the colour scheme) |
| Types not to use in `qml6` screens | `ApplicationWindow`, `QuitDialog`, `AboutPage`, `AboutDelegate`, `ColorSchemeDelegate` (they call `i18nd`, which `qml6` does not provide) |
| Sizes and colours | The screen's own (`u`, `Ui`, the palette). `BigscreenUI.Units` is not used for layout in screens that scale with the window |
| Module missing | Loader file with plain Qt Quick; message page; journal line; exit on OK or Back. The message page covers only what the loaded file imports: anything the entry file itself imports still fails the whole window when missing (found in remote #24) |
| Rows with something outside the card | `containmentMask: background`, so only the card takes clicks (found in remote #24) |
| A key that starts to work | Adopting a button type gives the item every key Qt's buttons take. Before adopting, record which of Return, Enter, Select and Space the item takes today; each new one is a felt change for the owner (found in remote #24) |
| Paddings | "As today" means the paddings the replaced control's style gave it, not 0 (found in remote #24) |
| Where a page's keys come from | Before adding a handler that intercepts Back, find out whether the page's keys reach Qt at all (found in remote #24: the capture page's do not) |

## Decisions for the owner

| | Decision | Recommendation | Effect of "no" |
|---|---|---|---|
| D1 | Install the pinned library system-wide on the test television, and let the suite only check and advise rather than build | **Decided and carried out** (installed 10 December 2026, against Qt 6.12.0). Needs root again after each Qt update until neon packages it | The private prefix under the user's data directory remains the documented fallback |
| D2 | Re-architect the Glance, Ambient and Assist settings windows to be focus-driven so they can use the library | No; leave them | Step 5 does not happen; nothing else changes |
| D3 | Bundle the library in Couchside's Flatpak for a `BackHandler`-only pilot from `Main.qml` | **Approved by the owner.** Still open inside it: the test wheel pin (step 4), recorded as the coordinator's reading of the owner's answer and to be confirmed in the pull request | n/a |
| D4 | Ask Flimmer's upstream to move its submodule to the official URL and the suite's pin, or carry that in the fork | Ask upstream first; do nothing in the fork meanwhile | Flimmer keeps an older library when bundled, and meets a newer one when built against the system's |
| D5 | Accept that Remote Settings gains run-time dependencies it does not have today (Kirigami, KColorScheme, the library) in exchange for the conventions | Yes; Plasma Bigscreen already installs Kirigami and KColorScheme | Step 1 does not happen and Bridge Status becomes the only adopter |
| D6 | Accept the felt changes: OK acts on release, held keys act once, Back is ignored during the 140 ms page fade (including the fade back after a save), mouse Back works. **Added by the reference migration (remote #24), and not on the list the owner was first told about: `Qt.Key_Select` now chooses a list row in Remote Settings, where rows took Return, Enter and Space only.** For Stremio TV (#59): a held Back acts once, mouse Back goes back | Yes, including Select: it is the remote's OK on some remotes, and Save already took it | The adopted types would need wrapping to undo upstream behaviour, which defeats the purpose. Refusing Select alone would mean a handler that swallows it on rows |
| D7 | Stremio TV's quit wording | **Decided: keep "Exit Stremio TV?"**, a deliberate difference from upstream's "Quit ...?" | n/a |

## Risks

| Risk | Likelihood | Mitigation |
|---|---|---|
| A look-preserving `ButtonDelegate` differs by a pixel row (insets, implicit sizes, font rendering through a different base type) | Medium. Did not happen in step 1: the start-up pages are identical | Explicit insets, paddings and heights; picture comparison; (c) process if anything remains. The comparison is run by hand with `scripts/ui-shots.sh`, not in CI |
| Pictures of pages reachable only by keys cannot prove anything, because the harness is not deterministic from run to run (found in remote #24) | Certain with the present harness | Reach states through start-up switches where possible; report key-driven pictures as unproven; H6 |
| Held keys are never exercised by an automated test (Qt Quick Test cannot send auto-repeat) | Certain | H4; a Python-driven test in the Couchside pilot if it can send one |
| The library changes API between the pin and a later commit (no stability promise, one tag) | Medium | One pin; moving it is a reviewed change with the full test list; the loader shows a message rather than a broken screen |
| Qt minor update on a television invalidates a hand-built module | Medium | `BUILD-INFO` and the `doctor` finding (in #29); rebuild commands. Rule: rebuild when Qt changes; `doctor` warns on any difference. Run 2 saw the Qt 6.11.1 build still load under 6.12.0, once; the 6.12 build cannot load on 6.11. A copy without `BUILD-INFO`, such as the television's `/usr` install, is known only to major.minor, so a patch update goes unnoticed |
| The module is absent on a television other than the test one after a suite update | High until distributions package it | Message page, install notice, `doctor`; services unaffected |
| `StackView` swallowing Back during transitions (measured) feels unresponsive | Low (140 ms) | Hardware check H3; if noticed, shorten the fade (a (c) item) |
| Software rendering (no GPU) draws upstream effects differently | Low; adopted types use the suite's own backgrounds | Offscreen pictures are always the software backend, so they cannot show this; the look on the real GPU is hardware check H6 |
| CI time grows by building the library | Low | About one minute per run in Remote's `ui` job. It is not cached: the shared workflow has no cache (found in remote #24) |
| A copy of the pin in a component's CI script or Flatpak manifest drifts from `versions.toml` | Medium: nothing checks it | The tracker's "Copies of the pin" table; the pull request that moves the pin changes every copy. An automated check is proposed, not built |
| Remote Settings on Qt older than 6.11 stops opening | Certain on such systems | Stated requirement; message page; the daemon is unaffected. The test television has 6.11 or newer |

## Rollback

Each step is one pull request per repository and touches only that repository's screen. Reverting the merge commit restores the previous screen; no data format, setting, D-Bus interface or service changes. The suite's step 0 is additive (an ignored table, a warning) and can stay when a screen is reverted. A released component is rolled back by releasing the revert; televisions follow through the normal update.

## Not part of this migration

- A shared settings component for Glance, Ambient and Assist (their duplication is real; the library does not solve it).
- Any change to passive overlays, the screensaver, Couchside's components, Stremio TV's web interface beyond the two Back fixes, or VacuumTube.
- Any restyle.
- Submitting anything to KDE. Proposals are collected for the owner in the upstream opportunities document.
