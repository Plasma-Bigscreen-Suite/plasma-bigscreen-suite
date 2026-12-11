# Bigscreen UI adoption: upstream audit

This is the audit of KDE's Bigscreen UI library that the adoption plan rests on. It records what the library is, what was read, what was run and what is still assumed. The plan is in [BIGSCREEN_UI_MIGRATION_PLAN.md](BIGSCREEN_UI_MIGRATION_PLAN.md), the per-component decisions in [BIGSCREEN_UI_COMPONENT_MATRIX.md](BIGSCREEN_UI_COMPONENT_MATRIX.md), the dependency decision in [BIGSCREEN_UI_DEPENDENCIES.md](BIGSCREEN_UI_DEPENDENCIES.md), the tests in [BIGSCREEN_UI_TESTING.md](BIGSCREEN_UI_TESTING.md), progress in [BIGSCREEN_UI_MIGRATION_TRACKER.md](BIGSCREEN_UI_MIGRATION_TRACKER.md) and proposals for upstream in [BIGSCREEN_UI_UPSTREAM_OPPORTUNITIES.md](BIGSCREEN_UI_UPSTREAM_OPPORTUNITIES.md). It continues the first look in [UPSTREAM_REUSE.md](UPSTREAM_REUSE.md) and item 4 of [MAINTAINABILITY_ROADMAP.md](MAINTAINABILITY_ROADMAP.md).

## What was audited

| Item | Value |
|---|---|
| Library | Bigscreen UI, `https://invent.kde.org/libraries/bigscreen-ui` (mirror `https://github.com/KDE/bigscreen-ui`) |
| Audited commit | `ef7d939b8de6485ae2a64a7bce21182cd7991df6` (7 December 2026), HEAD of `master` on both addresses on 10 December 2026 |
| Tags | `v0.1.0` only (`2ab509c`, 1 November 2026). `CMakeLists.txt` says `project(bigscreen-ui VERSION 0.1.0)` |
| History | 90 commits since 10 October 2026, one main author. The last commit that changes code is `27d9d97` (2 December 2026); the five after it are translation syncs |
| QML module | `org.kde.bigscreen.ui`, version 1.0 (`src/CMakeLists.txt`), one plugin `libbigscreenuiplugin.so` with the QML compiled in |
| Licence | LGPL-2.0-or-later for all C++ and 51 QML files; `BusyIndicator.qml` and `ItemDelegate.qml` are `LGPL-2.1-only OR LGPL-3.0-only OR LicenseRef-KDE-Accepted-LGPL`; the example pictures are CC-BY-SA-4.0 and are not installed unless `BUILD_EXAMPLES=ON` |

How it was audited: every file under `src/` and the gallery in `examples/` was read at that commit; the library was built and loaded on the suite's test television (below); the consumers named below were read on their default branches. Only APIs seen in the source are used in these documents.

## Build requirements

From `CMakeLists.txt` and `src/CMakeLists.txt` at the audited commit:

| Requirement | Value |
|---|---|
| CMake | 3.30 or newer |
| C++ | C++20 |
| Qt | 6.11.0 or newer: Core, Qml, Quick, QuickControls2. The sources include no private Qt header and link no private Qt module. The QML is compiled ahead of time into the plugin, and that generated code refers to private Qt symbols: two when built for Qt 6.11 (`QQmlPrivate::AOTCompiledContext::mark`, twice), three when built for Qt 6.12.0 (the same and `QQmlPrivate::AOTLookupValidation::validateLookupSignature`), measured with `nm` on the television's builds and in the Couchside evaluation; see [BIGSCREEN_UI_DEPENDENCIES.md](BIGSCREEN_UI_DEPENDENCIES.md), Qt ABI |
| KDE Frameworks | 6.14.0 or newer: ECM (build), Kirigami, I18n, ColorScheme, CoreAddons. `KF6::ColorScheme` is the only one named for linking in `src/CMakeLists.txt`; the built plugin needs KColorScheme and KConfigCore directly (`readelf -d`, runs 1 and 2). At run time the QML also imports Kirigami and `org.kde.coreaddons`, and the translated types need KI18n; the suite's `doctor` (plasma-bigscreen-suite #29) therefore looks for all of KColorScheme, KConfig, KCoreAddons, KI18n and Kirigami |
| Build tools | gettext (`msgfmt`, `msgmerge`): `ki18n_install(po)` runs at configure time and KF6I18n's CMake files refuse to configure without them |
| Run time (QML imports) | `QtQuick`, `QtQuick.Templates`, `QtQuick.Layouts`, `QtQuick.Effects`, `org.kde.kirigami`, `org.kde.coreaddons` |
| Options | `BUILD_EXAMPLES` (off by default) builds `bigscreen-ui-demo` |
| Tests | None. There is no test directory and no `add_test`; upstream CI runs REUSE, a build, qmllint and yamllint |

The README also lists qqc2-desktop-style. Nothing in `src/` imports `QtQuick.Controls` or a style: every control is built on `QtQuick.Templates` (commit `b3ed562`, "Use QQC2 Templates directly instead of relying on theme"), so the look does not depend on the application's Qt Quick Controls style. The gallery sets `QT_QUICK_CONTROLS_STYLE=org.kde.desktop` for its own controls.

`SafeArea` (Qt Quick 6.9) is used in nine files (`Page`, `ApplicationWindow`, `Toast`, `NavigationBar`, `ListView`, `GridView`, `ContentRail`, `RailView`, `PlayerOverlay`). `Rectangle.border.pixelAligned` is used in `ProgressBar`.

## Release and API stability

There is one tag, 0.1.0, and no statement about API stability. Between 0.1.0 and the audited commit, public behaviour changed four times in a month (`MediaCard` children and colour, `StackView` pops on Back, `ListView` margins, rail scrolling). Treat the API as unstable: pin one commit for the whole suite, and move the pin deliberately with the tests in [BIGSCREEN_UI_TESTING.md](BIGSCREEN_UI_TESTING.md).

Packaging seen on 10 December 2026 (Repology): Alpine 3.25 and edge, Fedora Rawhide, Void and openmamba carry 0.1.0; the AUR carries a git snapshot; KDE neon carries it in the testing and unstable editions. The neon user edition, which the televisions run, did not offer it on the test television before its update of 10 December (`apt-cache search bigscreen` listed no such package). To be re-checked after that update; see [BIGSCREEN_UI_DEPENDENCIES.md](BIGSCREEN_UI_DEPENDENCIES.md).

## `org.kde.bigscreen` and `org.kde.bigscreen.ui` are different modules

| | `org.kde.bigscreen` | `org.kde.bigscreen.ui` |
|---|---|---|
| Where it lives | Inside `plasma/plasma-bigscreen`, `components/bigscreenplugin` | Its own repository, `libraries/bigscreen-ui` |
| Shipped by | The `plasma-bigscreen` package (on the test television: `/usr/lib/x86_64-linux-gnu/qt6/qml/org/kde/bigscreen`, package version 6.8.2) | Its own package where a distribution has one; otherwise built from source |
| Module version | 254.0, the number KDE gives modules that are private to Plasma | 1.0 |
| Licence | GPL-2.0-or-later build files, mixed LGPL QML | LGPL-2.0-or-later |
| Types | `AbstractDelegate`, `Button`, `ButtonDelegate`, `ComboBoxDelegate`, `DelegateBackground`, `Dialog`, `DialogButtonBox`, `ItemDelegate`, `PopupBackground`, `ScrollablePage`, `SidebarOverlay`, `SidebarOverlayHeader`, `SwitchDelegate`, `TextDelegate`, `TextField`, `Units`, `NavigationSoundEffects`, `NavigationRumble`, a `BackHandler` and a `Global` C++ type | The 47 QML types and 4 C++ types listed below |
| Used by | The Plasma Bigscreen shell, its settings app, home screen, and web-app viewer | Applications |

Verified by reading both trees:

- Plasma Bigscreen itself does not use the new library. On `master` (`17c93d4`, version 6.8.80) no QML file imports `org.kde.bigscreen.ui` and 73 import `org.kde.bigscreen`; on `Plasma/6.8` (`3ef6d4a`, version 6.8.4) the counts are 0 and 72. Neither branch's CMake or CI files mention the library.
- The new library started as a copy of the shell's controls. Thirteen file names are shared; diffing the installed 6.8.2 files against the audited commit shows `DelegateBackground.qml` differing by 15 lines (a `checked` tint and a settable `borderHighlightWidth` were added) and the others by 20 to 170 lines.
- Dropped on the way: `SidebarOverlay` (replaced by `ContextDrawer`), `AbstractDelegate`, the navigation sound and rumble singletons, and the shell-only `Global` type.
- The applications that use the new library today: Plank Player (`KDE/plank-player`, 14 files), Aura Browser (`KDE/aura-browser`, 11 files), Discover's Bigscreen interface (`KDE/discover`, `discover/bigscreen`, 17 files), and Flimmer. All three KDE applications find it with `ecm_find_qmlmodule(org.kde.bigscreen.ui 1.0)`, a run-time requirement only; Plank Player's CI builds the library from `@same`.

What this means for the suite: `org.kde.bigscreen` is a private part of the shell with no promise of stability, present only where Plasma Bigscreen is installed. One suite screen imports it today (Bridge Status, `components/Card.qml`); that import is to be replaced. Having the shell installed does not provide `org.kde.bigscreen.ui`.

## Public types at the audited commit

File paths are under `src/` of the library. "Base" is what the type extends; `T.` is `QtQuick.Templates`.

### C++ (attached types and one singleton)

| Type | File | API | Behaviour read in the source |
|---|---|---|---|
| `BackHandler` (attached) | `backhandler.h`, `backhandler.cpp` | `enabled: bool` (true), `accepted: bool` (true), signal `activated()` | One event filter per window. On a key press of Escape or `Qt.Key_Back`, or the mouse Back button (acts on release), it walks from the window's active focus item up through its parents and calls `activated()` on each enabled, visible handler attached to one of those items, stopping at the first whose `accepted` is true. Auto-repeat presses are swallowed without emitting. Nothing happens when the window is not active. Attached to a `Popup` it uses the popup's content item's parent; attached to a `Window` it uses the window's content item. `Qt.Key_Backspace` is not handled |
| `EnterKeyHandler` (attached) | `enterkeyhandler.h`, `enterkeyhandler.cpp` | `enabled: bool` (true) | Event filter on the item. Return or Enter pressed sets the item's `down` property; on release it invokes the item's `click()`. If the item's `pressAndHold()` signal has a connection, holding for the platform's press-and-hold interval invokes `pressAndHold()` and the release then does not click. Auto-repeat is swallowed. Losing focus cancels. So the item must be an `AbstractButton` or have `down`, `click()` and optionally `pressAndHold()`. `Qt.Key_Select` is not handled |
| `KeyNavigationGroup` (attached) | `keynavigationgroup.h`, `keynavigationgroup.cpp` | `orientation: Qt.Orientations` (`Qt.Horizontal`), `enabled: bool` (true) | Event filter on the item. An arrow key along the orientation moves focus to the next or previous item in the focus chain if it is inside the group and lies in the direction of the key; hidden and disabled items are skipped; Left and Right swap in right-to-left layouts; keys with modifiers are ignored. It never wraps |
| `ColorSchemeManager` (singleton) | `colorschememanager.h`, `colorschememanager.cpp` | `model` (KColorSchemeManager's), `currentIndex: int` | On creation, outside a Plasma session (`XDG_CURRENT_DESKTOP` without `KDE`) and with no saved choice, it switches the whole application to the `BreezeDark` scheme. It reads and writes the `UiSettings` group of the application's own KConfig file. `ApplicationWindow` creates it |

### Window, pages, units

| Type | File | Base | Properties, signals, functions | Notes |
|---|---|---|---|---|
| `ApplicationWindow` | `qml/ApplicationWindow.qml` | `T.ApplicationWindow` | `pageStack` (read-only), `initialPage`, `navigationBar: Item`, `sidebar: Item`, `quitDialog: T.Popup`; `showPage(page)` | Sets the window colour from the Kirigami theme, always creates a `QuitDialog` and the `ColorSchemeManager`; Back on the navigation opens the quit dialog. Up goes to the navigation bar, Left to the sidebar |
| `Page` | `qml/Page.qml` | `T.Page` | `contentMargins` (`left`, `right`, `top`, `bottom`, read-only) | Title shown as a 48 px light heading; publishes its margins through `SafeArea.additionalMargins` |
| `ScrollablePage` | `qml/ScrollablePage.qml` | `Page` | default `content`, `flickable`; `ensureVisible(item)`, `scrollToTop()`, `scrollTo(contentY)` | Scrolls so the focused item is visible (watches the window's active focus item); content fades at top and bottom; padding of two grid units |
| `Units` (singleton) | `qml/Units.qml` | `QtObject` | `horizontalPadding`, `verticalPadding`, `verticalSpacing`, `horizontalSpacing`, font pixel sizes `small` 14, `default` 18, `heading` 22, `section` 30, `title` 48, `display` 72, `horizontalScreenMargin`, `verticalScreenMargin`, `horizontalScreenMarginFor(width)`, `verticalScreenMarginFor(height)`, `cardCornerRadius`, `focusBorderWidth` 4, `focusScale` 1.07 | Paddings and margins are multiples of `Kirigami.Units.gridUnit`; font sizes are fixed pixel values and do not scale with the screen height |

### Controls

| Type | File | Base | Own properties | Notes |
|---|---|---|---|---|
| `Label` | `qml/controls/Label.qml` | `T.Label` | `type`: `Label.Body`, `Small`, `Heading`, `Section`, `Title`, `Display` | Colour from the Kirigami theme; the three largest types are light weight |
| `Button` | `qml/controls/Button.qml` | `T.Button` | none | `DelegateBackground`; icon by `icon.name`; `EnterKeyHandler`; takes focus when pressed; `flat` removes the raised background |
| `RoundButton` | `qml/controls/RoundButton.qml` | `T.Button` | none | Circular, icon only |
| `Chip` | `qml/controls/Chip.qml` | `T.Button` | none | `checked` is drawn as selected |
| `ChipBar` | `qml/controls/ChipBar.qml` | `ListView` | `selectedIndex`, signal `activated(index)` | `model` is a list of strings |
| `Badge` | `qml/controls/Badge.qml` | `Label` | none | |
| `TextField` | `qml/controls/TextField.qml` | `T.TextField` | none | Own placeholder text item; 18 px font; one grid unit of padding |
| `SwitchIndicator` | `qml/controls/SwitchIndicator.qml` | `Item` | `checked`, `highlighted` | Drawing only |
| `ProgressBar` | `qml/controls/ProgressBar.qml` | `T.ProgressBar` | `separatorColor`, `grooveHeight` (read-only) | |
| `SeekBar` | `qml/controls/SeekBar.qml` | `T.Slider` | `separatorColor` (read-only) | |
| `BusyIndicator` | `qml/controls/BusyIndicator.qml` | `T.BusyIndicator` | none | |
| `PlaceholderMessage` | `qml/controls/PlaceholderMessage.qml` | `FocusScope` | `iconName`, `text`, `explanation`, `helpfulAction: T.Action` | |

### Delegates

| Type | File | Base | Own properties and signals | Notes |
|---|---|---|---|---|
| `ItemDelegate` | `qml/delegates/ItemDelegate.qml` | `T.ItemDelegate` | `raisedBackground: bool` | Base of the others. `Qt.StrongFocus`, hover on, `DelegateBackground` with the alternate colour, 3 px top and bottom insets, side insets unless in a vertical list or table, `Layout.fillWidth: true`. No `EnterKeyHandler` of its own |
| `ButtonDelegate` | `qml/delegates/ButtonDelegate.qml` | `ItemDelegate` | `description`, `descriptionItem`, `textFont`, `smallDescription`, `textItem`, `leading`, `leadingPadding`, `trailing`, `trailingPadding` | `EnterKeyHandler`; takes focus when pressed unless `focusPolicy` leaves out click focus |
| `SwitchDelegate` | `qml/delegates/SwitchDelegate.qml` | `T.SwitchDelegate` | as `ButtonDelegate` without `textFont`, plus `raisedBackground` | Switch drawn at the right; `toggled()` from the base |
| `ComboBoxDelegate` | `qml/delegates/ComboBoxDelegate.qml` | `ItemDelegate` | `model`, `currentIndex`, `currentValue`, `currentText`, `displayText`, `count`, `textRole`, `valueRole`, `highlightedIndex`, `indexOfValue(value)`, signals `activated(index)`, `dialogOpened()`, and the leading/trailing/description properties | Opens a `Dialog` with the choices as `ButtonDelegate`s |
| `TextDelegate` | `qml/delegates/TextDelegate.qml` | `ItemDelegate` | as `ButtonDelegate` without `textFont` | `Qt.NoFocus`: arrow keys skip it |
| `AboutDelegate` | `qml/delegates/AboutDelegate.qml` | `ButtonDelegate` | `aboutData` | Needs `KAboutData` set by a C++ host and a `pageStack` on the window |
| `ColorSchemeDelegate` | `qml/delegates/ColorSchemeDelegate.qml` | `ComboBoxDelegate` | none | Drives `ColorSchemeManager` |

### Navigation

| Type | File | Base | Own properties and signals |
|---|---|---|---|
| `StackView` | `qml/navigation/StackView.qml` | `T.StackView` | none. Back pops when `depth > 1` and the view is not busy; every transition is a cross-fade over `Kirigami.Units.longDuration` |
| `NavigationBar` | `qml/navigation/NavigationBar.qml` | `FocusScope` | `actions: list<T.Action>`, `currentIndex`, `leading`, `trailing`, `topPadding`, `bottomPadding`, signal `activated(index)` |
| `NavigationTab` | `qml/navigation/NavigationTab.qml` | `T.AbstractButton` | `selected`, `iconOnly` (read-only) |
| `Sidebar` | `qml/navigation/Sidebar.qml` | `FocusScope` | `mode` (`Sidebar.Rail`, `Expanded`, `Hidden`), `actions`, `currentIndex`, `title`, `iconName`, `footer`, `expandedWidth`, read-only `expanded`, `overlaying`, `collapsedWidth`, signals `activated(index)`, `dismissRequested()` |

### Overlays

| Type | File | Base | Own properties and functions | Notes |
|---|---|---|---|---|
| `Dialog` | `qml/overlays/Dialog.qml` | `T.Dialog` | `openFocusItem` (the footer by default) | Modal, centred in the overlay, 40 to 70 % of the width, no standard buttons by default; Back rejects and closes; opening moves focus to `openFocusItem`. It does not give focus back on closing: callers do that (`onAboutToHide` in the gallery, `onClosed` in Plank Player) |
| `DialogButtonBox` | `qml/overlays/DialogButtonBox.qml` | `T.DialogButtonBox` | `dialog` (required) | Buttons get icons by role; Left and Right move between them |
| `QuitDialog` | `qml/overlays/QuitDialog.qml` | `Dialog` | none | Calls `Qt.quit()` |
| `ContextDrawer` | `qml/overlays/ContextDrawer.qml` | `T.Popup` | `openFocusItem`, `header`, `content` | Modal panel sliding in from the right over 400 ms; Back closes |
| `ContextDrawerHeader` | `qml/overlays/ContextDrawerHeader.qml` | `ColumnLayout` | `title`, `subtitle`, `iconSource` | |
| `Toast` | `qml/overlays/Toast.qml` | `T.Control` | `text`, `iconName`, `timeout` (2500), `show(text, iconName)` | Anchors itself to the bottom centre of its parent |

### Views, media, utilities

| Type | File | Base | Own properties and functions |
|---|---|---|---|
| `ListView` | `qml/views/ListView.qml` | `ListView` | `rowWidth` (read-only). Margins from `SafeArea`, edge fade while it can scroll, highlight range, first row made current on focus |
| `GridView` | `qml/views/GridView.qml` | `GridView` | `columnSpacing`, `rowSpacing`, `scrollToCurrent()`, `scrollToCurrentInstant()` |
| `MediaGrid` | `qml/media/MediaGrid.qml` | `GridView` (the library's) | `minimumCardWidth`, `artworkAspectRatio`, `labelHeight`, read-only `columns`, `cardWidth`, `artworkHeight` |
| `MediaCard` | `qml/media/MediaCard.qml` | `T.ItemDelegate` | `source`, `subtitle`, `progress`, `watched`, `artworkWidth`, `artworkHeight`, `placeholderIconName`, `artworkColor`, default `artworkContent`, `artworkItem`, `hasLabels` |
| `ContentRail` | `qml/media/ContentRail.qml` | `FocusScope` | `title`, `leftPadding`, `rightPadding`, `model`, `delegate`, `currentIndex`, `currentItem`, `count`, `spacing`, `view` |
| `RailView` | `qml/media/RailView.qml` | `ListView` | default `rails`, `scrollToCurrent()` |
| `HeroBanner` | `qml/media/HeroBanner.qml` | `ColumnLayout` | `overline`, `title`, `metadata`, `badges`, `description`, `titlePixelSize`, `actionsVisible`, default `actions`, `actionRow` |
| `PlayerOverlay` | `qml/media/PlayerOverlay.qml` | `FocusScope` | `overline`, `title`, `metadata`, `position`, `duration`, `playing`, `busy`, `hasPrevious`, `hasNext`, `seekStep`, `autoHideDelay`, `actions`, read-only `shown`, `show()`, `hide()`, signals `playPauseRequested()`, `seekRequested(position)`, `previousRequested()`, `nextRequested()` |
| `BackdropImage` | `qml/media/BackdropImage.qml` | `Item` | `source`, `fadeColor`, `artworkOpacity`, `useAmbientFallback` |
| `AmbientBackground` | `qml/media/AmbientBackground.qml` | `Item` | `color`, `tint`, `intensity` |
| `AboutPage` | `qml/pages/AboutPage.qml` | `ScrollablePage` | `aboutData`, `getInvolvedUrl`, `donateUrl`, `showLibraries` |
| `DelegateBackground` | `qml/utils/DelegateBackground.qml` | `Item` | `control`, `raisedBackground`, `radius`, `highlighted`, `borderHighlighted`, `translucentHighlight`, `alternateBackgroundColor`, `borderHighlightWidth`, `checked` |
| `PopupBackground` | `qml/utils/PopupBackground.qml` | `Item` | none |
| `EdgeFadeEffect` | `qml/utils/EdgeFadeEffect.qml` | `MultiEffect` | `topFadeLength`, `bottomFadeLength` |

Six more files (`qml/private/`) are internal and must not be used: `AboutTextDialog`, `SidebarBackground`, `SidebarEntry`, `SidebarEntryView`, `SidebarHeader`, `SidebarScrim`. Properties and functions whose names start with two underscores are internal too.

## Cross-cutting behaviour

**Focus.** The library is focus-driven: a control looks focused when it has `activeFocus`, `EnterKeyHandler` and `KeyNavigationGroup` act on the item with active focus, and `BackHandler` starts from it. Controls take focus when pressed with a pointer. There is no notion of a selection held outside Qt's focus system.

**Back.** Escape, `Qt.Key_Back` and the mouse Back button, through `BackHandler`, innermost handler first. `Dialog`, `ContextDrawer`, `StackView` and `ApplicationWindow` attach handlers of their own.

**OK.** Return and Enter through `EnterKeyHandler`, acting on release, ignoring auto-repeat, with press-and-hold. `Qt.Key_Select` is not handled anywhere in the library, but the controls are Qt `AbstractButton`s, and Qt itself clicks a focused button on Space and on the platform's other button-press keys. Measured in run 2 under the offscreen platform: Space and `Qt.Key_Select` each click a `ButtonDelegate` exactly once with no handler of the screen's own. Which keys count in the live Plasma session depends on its platform theme and was not measured. A consequence the audit did not draw, found by the reference migration (bigscreen-remote #24): an item that did not take Select before takes it once it is an adopted button. Remote Settings' rows took Return, Enter and Space; they now also act on Select.

**Theming.** Colours come from `Kirigami.Theme` (several controls set the `Button`, `View` or `Window` colour set and stop inheriting). There is no theming hook of the library's own; an application changes the look of one control by replacing its `background` and `contentItem`, as with any Qt Quick Templates control. This is what makes it possible to keep the suite's own look on top of upstream behaviour.

**Sizing.** Spacing follows `Kirigami.Units.gridUnit` (18 px on the test television, where `Units.horizontalPadding` reads 18). Font sizes are fixed pixels. The suite's screens scale everything from the window height (for example `height / 1080` or `height / 28`); upstream does not.

**Animation.** Durations come from `Kirigami.Units` (`shortDuration`, `longDuration`, `veryLongDuration`), so they follow the desktop's animation speed setting; `ContextDrawer` uses a fixed 400 ms.

**Effects.** `DelegateBackground`, `PopupBackground`, `EdgeFadeEffect` and `AmbientBackground` use `QtQuick.Effects.MultiEffect`, which draws nothing with the software renderer (`QT_QUICK_BACKEND=software`). Tests that use the software renderer exercise behaviour but not these effects.

**Accessibility.** Roles and names come mostly from the Templates base types (a `T.Button` is a button whose name is its `text`), which Qt fills in only while an assistive technology is active: in an offscreen test a `ButtonDelegate` with a `text` reported an empty `Accessible.name` and no role (run 2). A screen that wants to test its names sets `Accessible.role` and `Accessible.name` itself. The library adds: heading roles on page titles, placeholders, rails and hero titles; `PageTab` on navigation tabs; `AlertMessage` on `Toast`; a combined name on `MediaCard`; and it hides inner labels that would repeat the control's name. No screen-reader pass was made in this audit.

**Translation.** User-visible strings of the library are in four files (`QuitDialog`, `AboutDelegate`, `ColorSchemeDelegate`, `AboutPage`), through `i18nd("bigscreen-ui", ...)`, with 20 translations. These calls need KDE's localized QML context, which a C++ host installs with `KLocalization::setupLocalizedContext(&engine)`. The strings in `PlayerOverlay` ("Play", "Pause", "Previous", "Next", "Playback position") are not translatable.

The number four was checked again on 10 December 2026, because the Couchside evaluation had said twelve. At the audited commit, `git grep i18n -- '*.qml'` matches 12 of the 64 QML files. With comments removed from each file, calls remain in four: `QuitDialog` (2), `AboutDelegate` (2), `ColorSchemeDelegate` (1) and `AboutPage` (18), 23 calls, all `i18nd`, `i18ndp` or `i18ndc`. In the other eight (`ScrollablePage`, `ChipBar`, `PlaceholderMessage`, `ContentRail`, `HeroBanner`, `MediaCard`, `RailView`, `NavigationBar`) every match, 18 in all, is an `i18n(...)` usage example inside a documentation comment, and no call remains. So four files call a translation function, and a fifth type, `ApplicationWindow`, is affected because it always creates a `QuitDialog`. The evaluation has been corrected to say the same.

## Built and loaded on the test television

Two runs are recorded; run 2 is the current state and the suite's tested set. Neither is a physical-remote or screen-reader pass.

### Run 1: before the television's update (historical)

10 December 2026, KDE neon 24.04 user edition, Qt 6.11.1, KDE Frameworks 6.31.0, Plasma Bigscreen 6.8.2, CMake 3.30.5, GCC 13.3.0, x86_64. No root.

The KDE Frameworks development packages and gettext were not installed. They were downloaded with `apt-get download` at the versions of the installed libraries, unpacked with `dpkg -x` into a private directory, and completed with links to the installed libraries, `libexec/kf6` helpers and Qt metatype files that the CMake files refer to. With that directory as `CMAKE_PREFIX_PATH`, the audited commit configured, built (`-j4`) and installed into a private prefix. The exact commands are in [BIGSCREEN_UI_DEPENDENCIES.md](BIGSCREEN_UI_DEPENDENCIES.md).

Results with `QT_QPA_PLATFORM=offscreen` under `dbus-run-session`, private `HOME` and XDG directories:

| Check | Result |
|---|---|
| `qml6 Trivial.qml` without the prefix on the import path | Fails: `module "org.kde.bigscreen.ui" is not installed`, "Did not load any objects" |
| The same with `QML_IMPORT_PATH=<prefix>/lib/x86_64-linux-gnu/qml`, and with `qml6 -I <that directory>` | Loads; `Units.horizontalPadding` is 18 and a `Button` has an implicit size of 94 by 41 |
| Qt Quick Test: Return on a focused `ButtonDelegate` clicks it; Down inside a `KeyNavigationGroup` moves to a `SwitchDelegate`, Return toggles it; Down again skips a `TextDelegate` | 5 of 5 passed |
| Qt Quick Test: Escape and `Qt.Key_Back` emit `BackHandler.activated` once each on the focus scope | Passed |
| Qt Quick Test: Escape closes an open `Dialog` and the handler behind it is not called | Passed |
| `ApplicationWindow`, `QuitDialog` and `ColorSchemeDelegate` in plain `qml6` | They load, with `ReferenceError: i18nd is not defined` and empty texts |
| Plugin dependencies (`ldd`, `readelf -d`) | Needs Qt 6 Core, Gui, Qml, Quick and KF6 ColorScheme and ConfigCore; all resolve to the system's libraries. Symbol versions were not inspected in this run |

### Run 2: after the television's update (the tested set)

10 December 2026, after the update and a reboot: KDE neon 24.04 user edition, **Qt 6.12.0, KDE Frameworks 6.32.0**, Plasma Bigscreen 6.8.4, CMake 3.30.5, GCC 13.3.0, x86_64. The development packages (`kf6-kirigami-dev`, `kf6-ki18n-dev`, `kf6-kcolorscheme-dev`, `kf6-kcoreaddons-dev`) and `gettext` are now installed from the archive. `apt-cache policy bigscreen-ui` finds no package.

Three copies of the audited commit were exercised:

| Copy | How it was made | Where |
|---|---|---|
| The run 1 plugin | Built against Qt 6.11.1 before the update | The old private prefix; loaded once under Qt 6.12.0, then deleted |
| System install | Built by the suite's coordinator with the system packages (`-DCMAKE_INSTALL_PREFIX=/usr -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF`), staged with `DESTDIR`, then installed by the owner with `sudo cmake --install` | `/usr/lib/x86_64-linux-gnu/qt6/qml/org/kde/bigscreen/ui` (57 entries) and `/usr/share/locale`. The installed `qmldir` and plugin are byte-identical to the staged ones. The files belong to no package |
| Private prefix | Rebuilt in this audit, no root, system packages only (`-DKDE_INSTALL_USE_QT_SYS_PATHS=OFF -DCMAKE_SKIP_INSTALL_RPATH=ON`); configure 2 s, build 1 min 18 s at `-j4`, 76 files, 72 MB with debug information | `~/src/bigscreen-suite/bsui-prefix`, QML directory `lib/x86_64-linux-gnu/qml` |

The private sysroot of run 1 is no longer needed and was removed.

Results with `QT_QPA_PLATFORM=offscreen` under `dbus-run-session`, private `HOME` and XDG directories:

| Check | Result |
|---|---|
| The run 1 plugin (built for Qt 6.11.1) under Qt 6.12.0, not rebuilt | Loads; the same 5 Qt Quick Test results pass. Whether Qt ran its compiled code or fell back to the embedded QML source was not determined |
| `qml6 Trivial.qml` with no import path | Loads from the system install; `Units.horizontalPadding` 18, `Button` 94 by 41, as in run 1 |
| The same with `QML_IMPORT_PATH` at the private prefix, at the staged tree, and with `qml6 -I` | Loads |
| The run 1 Qt Quick Test (`tst_import.qml`) against the private prefix and against the staged tree | 5 of 5 passed, each |
| Plugin dependencies of the rebuilt copy (`readelf -d`, `ldd`, `nm`) | Needs Qt 6 Core, Gui, Qml, Quick and KF6 ColorScheme and ConfigCore; nothing unresolved; no RPATH. Undefined Qt symbols: 206 `Qt_6`, 1 `Qt_6.12`, 3 `Qt_6_PRIVATE_API` |
| `ApplicationWindow`, `QuitDialog`, `ColorSchemeDelegate` in plain `qml6` | As run 1: `ReferenceError: i18nd is not defined`, empty texts, `Dialog.qml:43` TypeError; the private configuration directory stayed empty |
| The shell's private `org.kde.bigscreen` (now 6.8.4) against the library | Still separate files: `DelegateBackground` differs in 17 lines, `PopupBackground` 3, `Button` 25, `ButtonDelegate` 38, `Dialog` 68 |

Pattern tests (`tst_patterns.qml`, the patterns the plan prescribes; files in `plans/bigscreen-ui/proof/`): **14 of 14 passed**, against the system install and again against the private prefix.

| Pattern | Result |
|---|---|
| Initial focus lands on the first row of a list of look-preserving `ButtonDelegate`s inside a `StackView` page | Passed |
| Return and Enter each choose the row once | Passed |
| Space and `Qt.Key_Select`, with no handler of the screen's own | Each chooses once (Qt's own button handling) |
| Down moves the list; the new current row has active focus | Passed |
| A click chooses the row and focuses it; the list follows if the row sets `currentIndex` when pressed | Passed. Without that line the list's current row and the focused row part company, and focus is not on the current row after the next pop |
| Back: Escape pops a pushed page and the outer handler is not called; `Qt.Key_Back` at depth 1 calls the outer handler once | Passed |
| Back during a push transition | Swallowed: depth stays 2, outer handler not called |
| Mouse Back button on a pushed page | Pops once |
| `StackView` with the six transitions replaced (140 ms fade in, no exit) | Works; the new page ends at opacity 1 |
| A `ButtonDelegate` with replaced `background` and `contentItem`, insets and paddings 0, against the same drawing made of plain items | The two grabbed pictures are equal, unhighlighted and highlighted |
| `Accessible.name` and role of that row by default | Empty and none (see "Accessibility" above) |
| A `Loader` whose file imports a module that is not installed | `Loader.Error` |
| Entry file with a `Loader`: unattended picture of the loaded screen; and with a shadow `qmldir` hiding the module's types | Picture saved; with the module hidden the message page is shown, one line is logged, picture saved |

Notes from this run that the brief carries: under the offscreen platform Qt Quick uses the software backend whether or not it is asked for (`qt.scenegraph.general: Loading backend software`), so the "default backend" pictures are the same bytes; Qt Quick Test's `grabImage()` under that backend crops at the item's own `x` and `y`, so compared items must be direct children of the test's root; a picture grabbed from a window's content item does not include the window's `color`.

Not measured in run 2: a held key (auto-repeat) on `EnterKeyHandler` and `BackHandler`, and press-and-hold; both are read from the source only. This is still so for the screens run by `qml6`: Qt Quick Test cannot send auto-repeat events (bigscreen-remote #24). Couchside's Python tests can send one, and measured that `BackHandler` swallows a held Back (couchside #43; below).

Two rows of the table above need a qualification that later work found (bigscreen-bridge #35, couchside #43). A `Loader` reports `Loader.Error`, and a shadow `qmldir` hides the module, only for a file that uses a library type directly. A file that uses the library only through an attached type, such as `BigscreenUI.BackHandler.onActivated`, compiles without error when the type is absent, and the handler then does nothing. And a `Loader` cannot host a `Window`: since Qt 6.7 a `Window` created by a `Loader` inside a window-less item is never shown.

## Findings that shape the plan

1. **The library assumes Qt's focus system.** Remote Settings, Bridge Status and Couchside navigate that way. The settings windows of Glance, Ambient and Assist do not: their C++ controllers take every key and tell the view what is selected. Upstream's key, focus and Back handling cannot be used there without moving tested decisions out of C++.
2. **Upstream's default look is not the suite's.** Colours from the desktop theme, fixed font sizes, raised backgrounds with shadows, edge fades on lists. The owner's rule is to keep the present look, so upstream types are used as the behavioural base with the suite's own `background` and `contentItem`, or not at all. [BIGSCREEN_UI_COMPONENT_MATRIX.md](BIGSCREEN_UI_COMPONENT_MATRIX.md) says which for each component.
3. **`Qt.Key_Backspace` is not handled upstream, and `Qt.Key_Select` only by Qt's button base type.** On an adopted `Button` or delegate Select already clicks once (run 2, offscreen), so a handler of the screen's own for Select would click twice and must go; on anything that is not a button (Bridge Status's card) the screen's Select handler stays. Backspace as Back (Bridge Status) stays beside the upstream handler.
4. **Four types need a KDE C++ host.** `QuitDialog`, `AboutDelegate`, `ColorSchemeDelegate` and `AboutPage` call `i18nd`; `ApplicationWindow` always creates a `QuitDialog`. Screens run by plain `qml6` (Remote Settings, Bridge Status) must not use these five. The count of four was re-verified against the source (see "Translation" above).
5. **`ApplicationWindow` changes the colour scheme** outside Plasma and creates a settings file group. Not wanted in screens that keep their own colours.
6. **The floor rises.** The library needs Qt 6.11 and KDE Frameworks 6.14 with Kirigami. Remote Settings needs only Qt Quick and Controls today; Glance, Ambient and Assist build for Qt 6.8 (Assist's overlay 6.4) with a written rule of no KDE Frameworks.
7. **Flimmer's reference is stale.** See [BIGSCREEN_UI_DEPENDENCIES.md](BIGSCREEN_UI_DEPENDENCIES.md).
8. **`org.kde.bigscreen` is private to the shell** and Bridge Status depends on it.

## What the implementation pull requests added to this audit

Five implementation pull requests exist on 11 December 2026 (UTC). Merged by the owner: plasma-bigscreen-suite #29 (the pin and the `doctor` and `install` warnings) and stremio-tv #59 (two Back conventions). Drafts, open and awaiting the owner's review: bigscreen-remote #24 (Remote Settings, the reference migration), bigscreen-bridge #35 (Bridge Status) and couchside #43 (the `BackHandler` pilot). Their results are in [BIGSCREEN_UI_MIGRATION_TRACKER.md](BIGSCREEN_UI_MIGRATION_TRACKER.md) as their authors reported them. What they establish about the library, beyond the runs above:

- **The look-preserving approach holds for the types tried.** `StackView`, `BackHandler`, `ButtonDelegate` and `Button`, each with the application's own `background`, `contentItem` and transitions, gave pictures identical to the base for 38 states of Remote Settings at 1280x720, 1920x1080 and 3840x2160, the pages reached only by keys included, with no tolerance (remote #24). An earlier version of this point said the key-driven pages were not proven; they are now.
- **The public `DelegateBackground` draws what the shell's private one drew.** The two files differ in the licence line, an unused import, a border width that became a public property (still 2) and a `checked` tint that is applied only when the control is checked. For Bridge Status's card, which has no `checked`, 83 states at three sizes are pixel-identical before and after (bridge #35). Both lack the shadow under the software renderer alike.
- **`BackHandler` works on a `Kirigami.ApplicationWindow` driven from PySide6, inside a Flatpak** (couchside #43). Read in `src/backhandler.cpp` and confirmed by tests there: it is an event filter on the window for Escape and `Qt.Key_Back` with any modifiers, and for the mouse Back button, whose press and release are both consumed and which acts on release; it acts only while the window is active. A window `Shortcut` on Back would take the key before the filter sees it, so Kirigami's own Back shortcuts have to stay switched off, as Couchside already did.
- **A held Back is swallowed: measured once.** An auto-repeat key event sent from Python reaches `BackHandler`, which acts once (couchside #43). This is the only run behind what was read in `backhandler.cpp`. Auto-repeat on `EnterKeyHandler`, and press-and-hold, remain unmeasured, and no real remote has been tried.
- **Escape with a modifier counts as Back.** Because the handler ignores modifiers, Shift+Escape and Ctrl+Escape go back where a `Shortcut` for "Esc" did not (couchside #43).
- **What had to be set that this audit did not list**: `containmentMask: background` on a `ButtonDelegate` whose background does not cover the whole delegate, or the rest of the delegate takes clicks; and the paddings of the control that a `Button` replaces (Qt Quick Controls Basic's 6 and 8 in Remote), not 0.
- **Adoption costs lines; it does not save them.** Remote Settings' QML grew by 90 lines (1,283 to 1,373 over its five QML files; about 24 lines of custom key and pointer handling removed). Bridge Status's product files changed by 346 lines added and 190 removed, of which 189 are a move. Couchside's Back wiring is two lines, and its `src/` changed by 164 added and 44 removed. Finding 2 above still stands, and what is gained is the shared convention. Nothing in this audit should be read as expecting less code.
- **The library runs on Qt 6.11.2 with KDE Frameworks 6.30** (Fedora 45, Remote's CI container), on Qt 6.11.3 in the KDE Flatpak runtime 6.11 (Couchside), and on the television's 6.12.0 and 6.32.0. Ubuntu 24.04 has Qt 6.4 and cannot build or load it.
- **The plugin uses Qt-private symbols**, so it has to be rebuilt with the Qt it runs on, inside a Flatpak too: Couchside's module is rebuilt in the same change that moves the runtime (couchside #43).
- **How an installed copy can be identified**: its version from `kde-qmlmodule.version`; the Qt it was built for, to major.minor, from the plugin's `.note.qt.metadata` ELF note. Neither gives the commit or the Qt patch level; the suite's private builds add a `BUILD-INFO` file for those (#29).
- **Bundled size**: about 2.7 MB in Couchside's Flatpak (the stripped plugin is 2,456,240 bytes). The library's translation files are installed and unused there.

## Not verified

- ARM64: nothing was built or run on it.
- A physical remote, HDMI-CEC, the on-screen keyboard and a screen reader with any upstream control.
- Rendering of `MultiEffect` shadows and fades on the television's GPU inside a suite screen.
- Whether the neon user edition will carry a `bigscreen-ui` package, and when (it does not on 10 December 2026).
- Which keys the live Plasma session's platform theme treats as button-press keys (Select in particular); auto-repeat and press-and-hold on the handlers.
- The system install in the live session: every run here was offscreen.
- Upstream's intentions for API stability; nobody upstream was contacted.
