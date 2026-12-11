# Bigscreen UI adoption: component matrix

Every QML file on `origin/main` of the six repositories with a Qt Quick interface, what it does, the upstream type that could take over its behaviour, and the decision. Upstream facts are from [BIGSCREEN_UI_AUDIT.md](BIGSCREEN_UI_AUDIT.md) (commit `ef7d939b8de6485ae2a64a7bce21182cd7991df6`); the order of work is in [BIGSCREEN_UI_MIGRATION_PLAN.md](BIGSCREEN_UI_MIGRATION_PLAN.md). Stremio TV, VacuumTube and Couchside's runtime are covered in `plans/bigscreen-ui/EVAL_STREMIO_VACUUMTUBE_COUCHSIDE.md` (a working document outside this repository); its conclusions are repeated here where they decide a classification: Couchside keeps its own components and follows conventions only; Stremio TV keeps its web interface, with two small Back fixes in `ui/js/nav.js`; VacuumTube has nothing to migrate.

Revisions read: bigscreen-remote `0f8da7b`, bigscreen-bridge `c54b648`, plasma-glance `517d932`, plasma-ambient `fc6fd97`, plasma-assist `7a49d82`, couchside `a3b8148`.

Revised on 11 December 2026 (UTC) after five implementation pull requests: plasma-bigscreen-suite #29 and stremio-tv #59, merged by the owner; bigscreen-remote #24, bigscreen-bridge #35 and couchside #43, drafts that are open, not merged and awaiting owner review. The rows still describe `origin/main`; where a pull request did something other than the row planned, or found the row wrong, the cell says so and names the pull request. Bridge Status's `origin/main` has moved since it was read (`2922097` on 10 December 2026) and was not read again in full for this matrix; #35 is based on `2922097`.

## The rule every row is decided by

The owner's instruction: keep the interfaces looking as they do now. Upstream is adopted for behaviour (Back, OK, focus movement, dialog life cycle, delegate roles), not for its look. Each row therefore picks one of:

- **(a)** use the upstream type with `background`, `contentItem`, sizes and fonts set so the result looks as it does today;
- **(b)** keep the suite's component, with the technical reason;
- **(c)** accept a small visible change, listed for the owner's sign-off with before and after pictures.

No row plans a restyle. Rows marked (c) are collected at the end.

Classifications: **Replace with Bigscreen UI**, **Replace with Kirigami or QQC2**, **Adapt to upstream conventions** (keep the component, follow upstream behaviour or attach an upstream handler), **Retain-specialized**, **Remove-redundant**, **Defer**.

Complexity is the size of the change, not of the file: S (a few lines, one file), M (one component and its callers), L (navigation or structure changes).

## bigscreen-remote: Remote Settings (`ui/`, run by `qml6 ui/Main.qml`)

Five QML files, 1,283 lines (an earlier version said six files; the sixth file in `ui/` is an icon). Focus-driven: a `StackView` of pages, each a `FocusScope`. Own palette and one unit (`u = height / 28`) declared in `Main.qml`. No Kirigami today. One Qt Quick Test file (`tests/qml/tst_textpage.qml`, 8 results in CI job `ui`). `Main.qml` already takes `--page` and `--shot FILE` for unattended pictures.

In bigscreen-remote #24 (draft, not merged): six QML files, 1,373 lines, 90 more. The migration removed about 24 lines of custom key and pointer handling and added a loader, a message page, a self-test and the delegate's geometry settings. It buys a shared convention, not fewer lines.

| Component | Responsibility | Upstream equivalent (verified) | Size | Depends on | Behaviour and visual differences | Regression tests needed | Classification |
|---|---|---|---|---|---|---|---|
| `Main.qml`: `QQC2.StackView` | Page stack; fade-in 140 ms on push and pop, no exit transition; focuses the new page | `StackView` (`qml/navigation/StackView.qml`): same base type, adds Back-pops-when-deeper-than-one and cross-fades over `Kirigami.Units.longDuration` | S | Kirigami (for the type to load) | Upstream fades both pages and for longer. Decision (a): set `pushEnter`, `popEnter`, `replaceEnter` to the present 140 ms fade and the three exit transitions to `null`, as today. The view's own Back handler then does the popping (next row). While a transition runs (140 ms) upstream swallows Back without popping; today it pops. Implemented as planned in the draft, remote #24, in the new `App.qml`; the swallowing also applies to the fade back after a page saves and pops itself | Push and pop keep focus on the new page; Back on a pushed page pops exactly once; Back during a transition does nothing; pictures of settled pages are unchanged | Replace with Bigscreen UI (a) |
| `Main.qml`: `goBack()` and the window | Back pops, or quits on the first page | The `StackView`'s handler pops while `depth > 1`; a `BackHandler` on an item around the view quits when the view's handler is off (`depth` is 1) | S | | None visible. Mouse Back button starts to work; a held Back no longer repeats (today it pops once per repeat). `goBack()` stays for pages that leave by themselves (capture, a button that is gone). Implemented as planned in the draft, remote #24 | Back on first page quits; held Back pops one page (not testable in Qt Quick Test, which cannot send auto-repeat: hardware H4); mouse Back pops | Adapt to upstream conventions |
| `Page.qml` | Frame of every page: eyebrow, title, key badge, body, a footer of key hints parsed from an English string; Back and Escape call `app.goBack()` | `Page` (`qml/Page.qml`) for the frame; `BackHandler` for Back | S | | Upstream `Page` draws a 48 px light title and takes margins from `SafeArea`; it has no eyebrow, badge or hint footer. Decision (b) for the frame: keep it, because replacing it would change every page's layout. Decision for Back: remove the `Keys.onPressed` block; the stack view and the window-level handler above take over. A page that needs its own Back (none today) attaches `BigscreenUI.BackHandler` itself | Back and Escape leave the page once; auto-repeat does not (H4 only); the eight existing `tst_textpage` results, whose Back check moves to a handler in the test harness (nine results in remote #24: one added) | Adapt to upstream conventions |
| `MenuPage.qml`: row delegate | A row: section caption, card with title, detail, note pill and chevron; highlighted when current; Return, Enter, Space or a click runs it | `ButtonDelegate` (`qml/delegates/ButtonDelegate.qml`): `T.ItemDelegate` with `text`, `description`, `trailing`, `EnterKeyHandler`, focus on press | M | Kirigami | Upstream draws a theme-coloured raised background with a shadow, an 18 px title and a 14 px description. Decision (a): `ButtonDelegate` as the base with `background` (the present card and gradient), `contentItem` (the present title, detail, pill and chevron), `topInset`, `bottomInset` 0 and the present heights. Highlight keeps following `ListView.isCurrentItem`. Gains: a button's behaviour and (set explicitly) role and name for assistive technology, click on release, no repeat on a held OK. Space and `Qt.Key_Select` are handled by Qt's button base type (measured: one activation each), so no key handler of the screen's own remains on the row; today Select is not handled on rows at all. A press sets `list.currentIndex` so the list follows a click. Found in remote #24: (1) **Select on rows is therefore a new, felt behaviour**, not a preserved one; it was missing from the list of felt changes and is now flagged for the owner's sign-off (D6). (2) The caption is part of the delegate, so `containmentMask: background` is needed to keep clicks to the card; the top inset and top padding are the caption's height, not 0. (3) Disabled rows stay enabled and focusable and are guarded where they are chosen; their half opacity is applied to both `background` and `contentItem` | Return, Enter, Space, Select and click each run the row once; a held Return runs it once (H4 only); a disabled row does not run; a click on a caption does nothing; pictures of the buttons, button, timing and choice pages match before | Replace with Bigscreen UI (a) |
| `MenuPage.qml`: `ListView` and scroll indicator | Keeps the current row in the middle band, no highlight animation, thin position bar | `ListView` (`qml/views/ListView.qml`) | S | | Upstream adds safe-area margins, an edge fade and a different highlight range, all visible. Decision (b): keep Qt's `ListView` as it is | Existing behaviour only | Retain-specialized |
| `MenuPage.qml` used as confirmation (`confirmPage`) and as value picker (`choicePage`) | Full-page yes/no and one-of-many | `Dialog`, `ComboBoxDelegate` | L | | Both upstream types are pop-ups over a dimmed page: a different look and flow. Decision (b) | None | Retain-specialized |
| `TextPage.qml`: `QQC2.TextField` | One line of text, own background, named for assistive technology | `TextField` (`qml/controls/TextField.qml`) | S | | Both are `T.TextField`. Upstream adds theme colours, padding and a placeholder item, all of which would have to be overridden, for no behavioural gain. Decision (b): already a standard Qt control | The eight existing results | Retain-specialized |
| `TextPage.qml`: `QQC2.Button` "Save" | Save button with own background; Return, Enter and Select click it | `Button` (`qml/controls/Button.qml`): `T.Button` with `EnterKeyHandler` | S | Kirigami | Decision (a): upstream `Button` with the present `background` and `contentItem`; drop the `Keys` handlers for Return, Enter and Select: the first two come from `EnterKeyHandler`, Select from Qt's button base type (measured on a delegate; to be asserted for this button; asserted in remote #24). OK now acts on release. Found in remote #24: keeping the label where it was needs the paddings of the Qt Basic button that was replaced, 6 top and bottom and 8 left and right, not 0 | `tst_textpage`: Enter, Return, Space and Select on Save each save once; Save acts on release; a held Enter saves once (H4 only) | Replace with Bigscreen UI (a) |
| `Main.qml`: capture page, about page | Wait for a key press with a countdown; version and update text | none | | | Application-specific content inside `Page`. Found in remote #24: the capture page has no key grab in QML. The daemon's router takes the remote's next key, so the remote's Back never reaches Qt while the page listens, and no `BackHandler` was added. Escape from another keyboard leaves the page as before; the mouse Back button now does too, if the daemon does not capture the air remote's mouse buttons | Existing; "Add a button" asks the daemon for a key; Escape leaves | Retain-specialized |
| `Main.qml`: `--page` start-up | Opens a named page 700 ms after start, for unattended pictures | none | | | Found in remote #24: it stays on its timer, now in `App.qml`, because the backend's state arrives asynchronously | Pictures | Retain-specialized |
| `Backend.qml` | D-Bus calls to the daemon, release check | none | | `org.kde.plasma.workspace.dbus` | Not an interface component. Found in remote #24: it stays in the entry file, so without `org.kde.plasma.workspace.dbus` the window fails entirely, as before, and the "cannot open" message page is not shown | Existing | Retain-specialized |
| `tests/qml/tst_textpage.qml` | Text page test | | S | | Needs the module on the import path once `TextPage` imports it. In remote #24: also `tst_menupage.qml`, `tst_navigation.qml`, `tests/qml-missing`, `tests/qml-integration`; CI moved from Ubuntu 24.04 (Qt 6.4, too old) to Fedora 45 | | Adapt |

## bigscreen-bridge: Bridge Status (`bigscreen-status/`, run by `qml6 main.qml`)

22 QML files (15 interface, 7 test), 1,946 lines. Focus-driven list of cards. Already drawn with `Kirigami.Theme` colours and the shell's private `org.kde.bigscreen` `DelegateBackground`, so its look is already upstream's. Six Qt Quick Test files run by `tests/run.sh`.

| Component | Responsibility | Upstream equivalent (verified) | Size | Depends on | Behaviour and visual differences | Regression tests needed | Classification |
|---|---|---|---|---|---|---|---|
| `components/Card.qml`: `Bigscreen.DelegateBackground` | Card background and focus highlight, from `import org.kde.bigscreen as Bigscreen` | `DelegateBackground` (`qml/utils/DelegateBackground.qml`), the same file plus a `checked` tint (off for a card, which has no `checked`) and a settable border width (default 2, as before) | S | `org.kde.bigscreen.ui` instead of `plasma-bigscreen`'s private module | None expected: the 15 changed lines do not alter the unchecked drawing. Confirmed in bridge #35: 83 states at three sizes are pixel-identical before and after | Pictures of every fixture scenario, focused and unfocused card, identical with no tolerance (an earlier version said "within tolerance"; none was ever defined and none was needed); all six test files | Replace with Bigscreen UI (a) |
| `components/Card.qml`: OK handling | Return, Enter, Select toggles "data sources" or runs `activate` | `EnterKeyHandler` | | | The card is an `Item`, not a button: `EnterKeyHandler` needs `down` and `click()`. Making the card a `T.ItemDelegate` would work but its key handler order (`keyHandler` first) and focus rectangle are covered by tests. Decision (b) now | Existing | Retain-specialized |
| `main.qml`: Back handling | Escape, Back or Backspace folds an open card, else quits | `BackHandler` on the page `FocusScope` | S | | None visible. Mouse Back starts to work; held Back acts once. `Qt.Key_Backspace` is not handled upstream: keep a `Keys.onPressed` for it | `tst_live_back`, `tst_live`: Back folds then quits; Backspace still does; held Back acts once (not testable in Qt Quick Test; bridge #35). In #35 the handler is on the page's `FocusScope` in a new `App.qml` | Adapt to upstream conventions |
| `components/UpdateSection.qml`: Back while asking | Escape, Back, Backspace answer "Cancel" | `BackHandler` on the card, enabled while `confirming` | S | | None visible. The card's handler is deeper in the focus chain than the page's, so it wins | `tst_update`: Back cancels the question and does not close the screen | Adapt to upstream conventions |
| `components/UpdateSection.qml`: action pills | Two pills chosen with Left and Right, run with OK, drawn by the card | `Button` in a row with `KeyNavigationGroup` | M | | Would move focus from the card to a child button and change what Up and Down do from a pill. Decision (b): the single-focus-stop card is the screen's navigation model | Existing | Retain-specialized |
| `main.qml`: `QQC2.ApplicationWindow` | Window, colour from the theme | `ApplicationWindow` | | | Upstream's creates a quit dialog that needs a KDE C++ host and may change the colour scheme (audit, findings 4 and 5). Decision (b). Found in bridge #35: the window's background, palette and default font come from `QQC2.ApplicationWindow`, so it also stays the entry file, with a `Loader` for the page and a message page for a missing library; the rule "the entry file imports Qt Quick only" does not apply here | None | Retain-specialized |
| `main.qml`: `ListView` of cards | Keeps the focused card visible; cards reveal themselves when they grow | `ListView` | | | Upstream adds margins and an edge fade. Decision (b) | Existing | Retain-specialized |
| `QQC2.Label` (in 12 files) | Text | `Label` | M | | Both colour text from the theme. `QQC2.Label` comes from whatever Qt Quick Controls style `qml6` picks; upstream's does not depend on a style. Every use sets its own `font.pixelSize`, so sizes would not change. Low value; do with the card or not at all | Pictures | Defer |
| `components/Pill.qml`, `Tile.qml`, `Bar.qml` | Status pill, labelled value, level bar | `Badge`, none, `ProgressBar` | | | Upstream `Badge` and `ProgressBar` look different (sizes, borders) and carry no tone colour. Decision (b) | None | Retain-specialized |
| `components/OverviewSection`, `PairingSection`, `AppSection`, `LightsSection`, `MprisSection`, `CommandsSection`, `WarningsSection` | Card contents | none | | | Compositions of the above | Existing | Retain-specialized |
| `components/Ui.qml` | Sizes scaled from the window height, current data, clock | `Units` | | | Upstream units do not scale with the window. Decision (b) | None | Retain-specialized |
| `components/LiveSource.qml` | Reads the bridge over D-Bus | none | | `org.kde.plasma.workspace.dbus` | Not an interface component. In bridge #35 it stays a `Loader` in the window, active from the start: without the Plasma module the page shows "Connecting...", as before, and the message page is not shown | Existing | Retain-specialized |
| `tests/*.qml` | Key tests | | S | | Need the new module on the import path (`tests/run.sh`, `tests/Dockerfile`). In bridge #35: the test image builds the library at the pin; the six files go from 36 results to 44; a missing-module test and a flow against the bridge's own code are added | | Adapt |

## plasma-glance (`qml/`, compiled into the service)

15 QML files, 1,480 lines. Repository rules: "No logic in QML", "C++20 and Qt >= 6.8", "No KDE Frameworks" (`AGENTS.md`).

| Component | Responsibility | Upstream equivalent | Behaviour and visual differences | Classification |
|---|---|---|---|---|
| `Settings.qml` (689 lines, inline `Focusable`) | Settings window: status card, sections, rows, choice lists, confirmation, text entry, hint bar. Every key goes to `SettingsController::key()` (913 lines of C++, 908 lines of tests); the view shows `settings.page`, `settings.row` and so on. No item in it takes focus except the text field | `ScrollablePage`, `ButtonDelegate`, `SwitchDelegate`, `ComboBoxDelegate`, `Dialog`, `TextField`, `KeyNavigationGroup`, `BackHandler` | Upstream is focus-driven; this window is not. Using upstream behaviour means moving navigation, Back and OK out of tested C++ into QML, against the repository's own rule, and raising its floor from Qt 6.8 without KDE Frameworks to Qt 6.11 with Kirigami. Using upstream types only as drawing (with focus disabled) gains nothing over plain items. Decision (b) | Defer (owner decision D2 in the plan) |
| `Settings.qml`: `Controls.TextField` | Text entry with no background; standard Qt editor | `TextField` | Already a standard control (LRS-12, plasma-glance #13) | Retain-specialized |
| `ControlsView.qml` | Quick menu drawn from the provider's state; no key handling in QML | `ContextDrawer`, `ButtonDelegate` | A layer-shell overlay that never has Qt focus; the provider decides the focused tile | Retain-specialized |
| `Overlay.qml`, `Card.qml`, `Spinner.qml`, `ErrorState.qml`, `NotificationView.qml`, `SensorView.qml`, `TimerView.qml`, `WeatherView.qml` | Passive cards over other applications | `Toast`, `BusyIndicator`, `PlaceholderMessage` for some | Passive, no input, own high-contrast look sized from the provider. Upstream equivalents would change the look and add Kirigami to a surface drawn over video | Retain-specialized |
| `CameraView.qml`, `CamerasView.qml`, `PictureView.qml`, `VideoView.qml`, `DashboardView.qml` | Camera, picture, video and web content | none | No upstream equivalent | Retain-specialized |

## plasma-ambient (`qml/`, compiled into the service)

8 QML files, 1,708 lines. Same rules as Glance; releases are built with the Qt 6.8.3 SDK.

| Component | Responsibility | Upstream equivalent | Behaviour and visual differences | Classification |
|---|---|---|---|---|
| `Settings.qml` (889 lines, inline `Focusable`) | Settings window on the same pattern as Glance's; keys go to `SettingsController::key()` (1,724 lines of C++, 2,623 lines of tests) | as Glance | As Glance | Defer (D2) |
| `ScenePreview.qml` | Muted preview of a scenery stream inside the settings window | none | No equivalent | Retain-specialized |
| `Ambient.qml`, `Layer.qml`, `VideoLayer.qml`, `Fallback.qml`, `ClockBlock.qml`, `InfoBlock.qml` | The screensaver: cross-fading pictures, video, clock and credits placed by the C++ bridge for burn-in protection | `BackdropImage`, `AmbientBackground` superficially | Passive, no input, render-thread animators, positions decided in C++. Upstream's backdrops have fixed gradients and no drift | Retain-specialized |

## plasma-assist (`overlay/qml/`, compiled into two programs)

8 QML files, 1,081 lines. Overlay builds for Qt 6.4 or newer.

| Component | Responsibility | Upstream equivalent | Behaviour and visual differences | Classification |
|---|---|---|---|---|
| `Settings.qml` (703 lines, inline `Focusable`) | Settings window of `plasma-assist-settings`, a separate ordinary window; keys go to `SettingsModel::key()` (1,195 lines of C++, 1,119 lines of unit tests, 654 of view tests) | as Glance | As Glance. This is the easiest of the three to convert if D2 is ever taken, because it is its own process | Defer (D2) |
| `Overlay.qml`, `Panel.qml`, `Captions.qml`, `Waveform.qml`, `MicDot.qml`, `EdgeGlow.qml`, `EdgeGlowFallback.qml` | Voice feedback over other applications; "takes no input" | none | Passive, shader-drawn, no focus | Retain-specialized |

### Duplication between Glance, Ambient and Assist

The three `Settings.qml` files are the same design copied: the same `Focusable` component, layout and key routing. Line-level differences: Glance and Ambient 292, Glance and Assist 348, Ambient and Assist 534 (of 689 to 889 lines each). Ambient's file says so ("the suite's settings pattern, shared with Glance and Assist"). This is the largest duplicated interface code in the suite, and Bigscreen UI does not remove it. Sharing it is a suite matter outside this migration; noted in the plan under "Not part of this migration".

## couchside (`src/couchside/ui/qml/`, PySide6 in a Flatpak)

42 interface QML files and 4 JavaScript files, 5,465 lines; 6 test harness QML files. Focus-driven. Own look in `Theme.qml`: near-black, two accent colours as a gradient, a focus ring with a glow, sizes for 1080p scaled by `u`. Only `Main.qml` imports Kirigami; `Shell.qml` and everything under it is kept free of it so that 8 test files load it with the PyPI PySide6 wheel on a plain CI runner.

The evaluation's conclusion, which this matrix follows: the library builds and loads in Couchside's real runtime, but an import below `Main.qml` breaks the wheel-based tests, and a plugin built for one Qt cannot be relied on under another Qt's wheel. So every row below is (b) or Defer; the "upstream equivalent" column records what would apply if that changes.

| Component | Responsibility | Upstream equivalent | Behaviour and visual differences | Classification |
|---|---|---|---|---|
| `FocusButton.qml` | Round icon button; gradient disc for play; name shown above while focused; Return, Enter, Select click | `RoundButton` + `EnterKeyHandler` | Upstream: theme colours, no label bubble, no "on" dot, no Select. As (a) it would keep `background` and `contentItem` and gain click-on-release and hold | Defer |
| `PillButton.qml` | Text button, gradient when `strong` | `Button` + `EnterKeyHandler` | As above | Defer |
| `Chip.qml` | Pill with dot or icon, `active` and `warn` states | `Chip` | Upstream has `checked` only | Defer |
| `ListRow.qml` | List row with art, title, subtitle, badges, trailing text, hint; emits `activated()`; ignores auto-repeat itself | `ButtonDelegate` | A `FocusScope`, not a button: needs rebuilding on `T.ItemDelegate` to take `EnterKeyHandler` | Defer |
| `MediaCardItem.qml` | Square art card, grows and gets the ring when focused | `MediaCard` | Upstream: 1.07 scale, border, shadow, theme colours, progress bar | Defer |
| `ActionSheet.qml` | Modal list of actions; ignores OK within 300 ms of opening and a held OK; returns focus to the opener or reports it lost | `Dialog` with a list, or `ContextDrawer` | Upstream dialogs do not give focus back by themselves and have no double-press guard; different look | Retain-specialized |
| `Toast.qml` | Message for 4 s, bound to the controller's `toast` | `Toast` | Upstream: 2.5 s, `show()` call, theme colours; adds an alert role, which Couchside's lacks | Adapt to upstream conventions, optional (add `Accessible.role: Accessible.AlertMessage`; no import needed) |
| `TvTextField.qml` | `QQC2.TextField` with the shared typing and Enter policy | `TextField` | Already a standard control (LRS-12) | Retain-specialized |
| `FocusRing.qml`, `GradientFill.qml`, `Theme.qml`, `Icon.qml` | The look: ring, gradient, colours and sizes, path-drawn icons | `DelegateBackground`, `Units`, `Kirigami.Icon` | These are the look the owner wants kept | Retain-specialized |
| `Shell.qml`, `nav.js` | Top bar, the current screen, overlays; Back and Esc as a window `Shortcut` calling `goBack()`; exit confirmation | `BackHandler`, `ApplicationWindow`, `QuitDialog` | Behaviour already matches upstream's order (overlay, back, confirm exit). The mouse Back button is not handled. In couchside #43 the `Shortcut` stays behind a `backShortcut` switch, on by default, which the real window turns off; `goBack()` and its order are unchanged | Adapt to upstream conventions, optional and only after a look at the real remote (handle the mouse Back button when `Shell.qml` runs alone; no import needed). With #43 the real window gets mouse Back from `BackHandler` |
| `Main.qml` | `Kirigami.ApplicationWindow` around `Shell`; switches Kirigami's own Back shortcut off | `ApplicationWindow` | Upstream's would bring its own quit dialog and colour scheme handling | Retain-specialized; the place of the approved `BackHandler`-only pilot, with the library as a pinned module in the Flatpak manifest (plan, step 4). As built in couchside #43 (draft): this window moves unchanged to a new `App.qml`, which gets `BigscreenUI.BackHandler`; `Main.qml` becomes a small entry file that imports Qt Quick only, creates the window, and shows a message page if it cannot |
| `TopBar.qml` | Name, tabs, speaker chip, settings; Left and Right without wrap | `NavigationBar`, `NavigationTab` | Upstream: text tabs with an underline, theme colours | Retain-specialized |
| `SetupPage.qml` | Two-pane settings, 731 lines, 22 key handlers | `ScrollablePage`, `SwitchDelegate`, `ComboBoxDelegate` | Largest candidate if Couchside ever adopts delegates; different look | Defer |
| `LibraryPage.qml`, `QueuePage.qml`, `SpeakersPage.qml`, `GuestsPage.qml`, `LogsPage.qml`, `ContentPage.qml` | Screens made of the components above | `ContentRail`, `RailView`, `ListView`, `HeroBanner` | Own row copies to keep focus across model resets; own layouts | Retain-specialized |
| `GroupEditor.qml`, `ServerQuestion.qml`, `AdminCodeOverlay.qml`, `PairingOverlay.qml`, `VolumePopup.qml` | Overlays that hold focus and swallow keys | `Dialog` | Upstream dialogs are `Popup`s with their own look; these rely on the window `Shortcut` for Back | Retain-specialized |
| `NowPlayingPage.qml`, `UpNext.qml`, `SongCard.qml`, `TrackProgress.qml`, `Cover.qml`, `CrossfadeImage.qml`, `ArtBackground.qml`, `LyricsView.qml` | Now Playing | `PlayerOverlay`, `SeekBar`, `BackdropImage` | Upstream's player overlay is for video with seeking; this is a music screen with no seeking | Retain-specialized |
| `VisualizerPage.qml`, `VizScene.qml`, `BeatGlow.qml`, `EdgeLights.qml`, `viz.js` | Visualizer and party lights | none | No equivalent | Retain-specialized |
| `QrCard.qml`, `QrCode.qml`, `ScreenTitle.qml`, `queue.js`, `typing.js` | Guest QR, headings, helpers | none | No equivalent | Retain-specialized |

## stremio-tv and VacuumTube (no QML to migrate)

From the evaluation. Stremio TV's interface is one web page in Qt WebEngine over a libmpv item; the library cannot be used from it. Two of upstream's Back conventions are worth following there, neither visible: a held Back acts once (return early on `e.repeat` in the Back branch of `onKeyDown`, as the Enter branch does), and the mouse Back button goes back (`mouseup` with `button === 3` in `Nav.init()`). Classification: Adapt to upstream conventions. Implemented in stremio-tv #59 (merged by the owner on 11 December 2026 (UTC), released in v0.10.5), which corrected this paragraph in three places: `ui/js/player.js` had real held-Back bugs (a held Back hid the controls and then closed the player), fixed by widening its one existing repeat check from OK to OK and Back; `ui/js/profiles.js` needed no change, because it hands Back on to `Nav`; and the mouse Back button is passed through the same `onKeyDown` path as the key rather than calling the back handler, so the player, the trailer and modals handle it. VacuumTube's fork adds no interface of its own: Retain, nothing to do.

## Components repeated across repositories

| What | Where | Upstream help |
|---|---|---|
| "Return, Enter or Select activates, once" key handlers | Remote (`MenuPage`, `TextPage`), Bridge Status (`Card`), Couchside (`FocusButton`, `PillButton`, `Chip`, `ListRow`, `MediaCardItem`, and more) | `EnterKeyHandler` covers Return and Enter, and Qt's button base type covers Space and Select, on anything that is a button; on plain items (Bridge Status's card, Couchside's rows) the local handlers stay |
| "Escape or Back leaves" handlers | Remote (`Page`), Bridge Status (`main.qml`, `UpdateSection`), Couchside (`Shell`) | `BackHandler` |
| A unit derived from the window height | Remote (`u = height / 28`), Bridge Status (`Ui.scale = height / 1080`), Glance, Ambient, Assist (`unit = height / 1080`), Couchside (`u`) | None: upstream sizes do not scale with the window |
| The controller-driven settings window with `Focusable` | Glance, Ambient, Assist | None |
| Offscreen test wrapper with private home and bus | Remote `scripts/test-ui.sh`, Bridge `bigscreen-status/tests/run.sh` | None; both need the module's import path added (done in remote #24 and bridge #35) |

## Visible changes for the owner's sign-off

None are planned, and none was found: Remote Settings' 38 states (remote #24), Bridge Status's 83 (bridge #35) and Couchside's 32 (couchside #43) are pixel-identical before and after at three sizes, with no tolerance; Stremio TV's 10 screens are identical at 1920x1080 (stremio #59; the player overlay was not compared). Behaviour changes that are not visible in a picture but can be felt, all following upstream and all awaiting the owner's sign-off (decision D6):

| Where | Change | Why |
|---|---|---|
| Remote Settings | OK acts when the key is released, not when it is pressed (rows and Save; Space too) | `EnterKeyHandler` and Qt's button semantics |
| Remote Settings | A held OK acts once instead of repeating | `EnterKeyHandler` |
| Remote Settings, Bridge Status, Couchside | A held Back acts once instead of repeating. In Bridge Status a held Back used to fold the card and then close the screen; in Couchside it used to walk on to the exit question | `BackHandler` |
| Remote Settings, Bridge Status, Couchside | The mouse (air-mouse) Back button goes back, on release. In Bridge Status it folds, closes, and answers "Cancel" to the update question | `BackHandler` |
| Couchside | Escape with Shift or Ctrl held goes back; before, it did nothing. Found by the pilot (couchside #43) | `BackHandler` ignores modifiers |
| Remote Settings | Back pressed during the 140 ms page fade is ignored, including the fade back after a save | `StackView` |
| Remote Settings | **`Qt.Key_Select` chooses a list row. Before, rows took Return, Enter and Space only.** Found by the reference migration (remote #24); it was not on the list the owner was first told about | Qt's own button keys, once a row is a button |
| Stremio TV | A held Back acts once; the mouse Back button goes back (stremio #59, merged by the owner and released) | Upstream's conventions, followed in the web interface |

An earlier version of this table listed the OK changes for Bridge Status as well. They do not apply there: Bridge Status's card keeps its own OK handling and is not a button. #35 tested that OK (Return, Enter, Select) still acts on press, once, and that Backspace is unchanged. In Couchside, Back still acts on the press, and Alt+Left and Backspace still do nothing.

If a picture comparison in an implementation pull request shows any difference, that pull request lists it as a (c) item with both pictures and waits for the owner.

## Totals

| Repository | Replace with Bigscreen UI | Adapt | Retain | Defer |
|---|---|---|---|---|
| bigscreen-remote | 3 (stack view, row delegate, Save button) | 3 (Back, page, test) | 5 | 0 |
| bigscreen-bridge | 1 (card background) | 3 (Back twice, tests) | 9 | 1 (labels) |
| plasma-glance | 0 | 0 | 14 files | 1 (settings window) |
| plasma-ambient | 0 | 0 | 7 files | 1 (settings window) |
| plasma-assist | 0 | 0 | 7 files | 1 (settings window) |
| couchside | 0 | 2 optional (toast role, mouse Back; no import) | 30 files | 6 components |
