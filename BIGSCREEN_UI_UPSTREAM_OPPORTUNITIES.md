# Bigscreen UI adoption: upstream opportunities

Things found while reading and running KDE's Bigscreen UI library that could be reported or offered to its maintainers. **This is a list for the owner to review. Nothing here has been sent to KDE: no issue, no merge request, no message.** Whether to send any of it, in whose name and in what form, is the owner's decision.

All references are to commit `ef7d939b8de6485ae2a64a7bce21182cd7991df6` of `https://invent.kde.org/libraries/bigscreen-ui` ([BIGSCREEN_UI_AUDIT.md](BIGSCREEN_UI_AUDIT.md)). "Measured" means run on the test television (run 1 on Qt 6.11.1, repeated in run 2 on Qt 6.12.0 unless stated); "read" means from the source only. Before anything is sent, check it against upstream's current head: the library is moving (90 commits in two months) and an item may already be fixed.

The library is young, has no stated API stability and one tag. Small, specific, well-evidenced reports are more likely to be welcome than design proposals. The items are ordered by how much they would help the suite.

## Would remove local code in the suite

| # | Observation | Evidence | Possible proposal | Value to the suite |
|---|---|---|---|---|
| 1 | `EnterKeyHandler` acts on Return and Enter only. `Qt.Key_Select` (OK on some remotes) is clicked by Qt's own button handling instead, so it works, but by a different path: it does not get the handler's press-and-hold, and whether it is a button-press key depends on the platform theme | Read: `src/enterkeyhandler.cpp:69`. Measured in run 2 (offscreen platform): Select and Space each click a `ButtonDelegate` once | Accept `Qt::Key_Select` in the handler too, so OK behaves the same whichever key a remote sends | Small: consistency of hold behaviour. No local code depends on it. Seen in the reference migration (bigscreen-remote #24): because Select comes from Qt and not from the handler, an adopted row acts on Select whether or not the application wanted that key; Remote's rows gained it |
| 2 | `BackHandler` acts on Escape, `Qt.Key_Back` and the mouse Back button. `Qt.Key_Backspace`, which some remotes and keyboards send for Back, is not included | Read: `src/backhandler.cpp:64` | Probably not a proposal: Backspace is needed by text fields, and upstream's choice is defensible. Record only | Bridge Status keeps its own Backspace case |
| 3 | `ListView` and `GridView` always apply safe-area margins, extra top room and an edge fade | Read: `src/qml/views/ListView.qml:20-28` and the fade further down | Properties to switch the fade and the margins off | Would let screens with their own layout use upstream's views; today the suite keeps Qt's |
| 4 | `Dialog` does not return focus to the item that had it when it closes; every caller does it by hand | Read: `src/qml/overlays/Dialog.qml` (`onOpened` focuses, nothing on close); upstream's own callers restore focus themselves | Remember the focused item on open and restore it on close, as an opt-out default | Would matter if Couchside's sheets or any confirmation ever move to `Dialog` |

## Defects and rough edges

| # | Observation | Evidence | Possible proposal |
|---|---|---|---|
| 5 | Types that call `i18nd()` fail in a host without KDE's localisation context: `ReferenceError: i18nd is not defined`, empty texts. `ApplicationWindow` always creates a `QuitDialog`, so the library's main window type cannot be used from `qml6` or from a non-KDE host (PySide, plain `QQmlApplicationEngine`) without the error | Measured: `QuitDialog.qml:24` and `:16` under `qml6`; also seen in the Couchside evaluation under PySide6. Callers: `QuitDialog`, `AboutPage`, `AboutDelegate`, `ColorSchemeDelegate`. Counted again at the pinned commit on 10 December 2026: these four files, 23 calls; eight other files mention `i18n(...)` only in documentation comments | Document the requirement (a `KLocalizedContext` on the engine) in the README; or create the quit dialog lazily; or have the plugin install the context itself |
| 6 | `Dialog.qml:43`: `TypeError: Cannot read property 'width' of null` while the dialog has no parent yet | Measured: logged when a `QuitDialog` is created as a plain child item | `parent ? ... : 0`, as `Toast.qml` already does |
| 7 | `PlayerOverlay` has untranslated user-visible strings ("Previous", "Pause", "Play", "Next", "Back %1 seconds", "Forward %1 seconds", and the accessible name "Playback position") | Read: `src/qml/media/PlayerOverlay.qml:278-344` | Wrap in `i18nd`; note this adds the item 5 requirement to that type |
| 8 | The documentation of `leadingPadding` gives a default that differs from the code (`Kirigami.Units.gridUnit` in `ButtonDelegate`, `TextDelegate`, `SwitchDelegate`, `ComboBoxDelegate`) | Read: `src/qml/delegates/ButtonDelegate.qml:62` and the comment above it | Correct the comment |
| 9 | The README lists `qqc2-desktop-style` as a dependency; no file imports it or a Qt Quick Controls style (every control is built on `QtQuick.Templates`) | Read: `README.md:21`; no `QtQuick.Controls` style import in `src/` | Remove it from the list, or say what needs it |
| 10 | `Toast` anchors itself to its parent's bottom centre | Read: `src/qml/overlays/Toast.qml:51-53` | Not a defect; a note in the documentation that it cannot be placed in a layout |
| 11 | `StackView` ignores Back while a transition runs (`busy`), rather than queueing or finishing it | Read: `src/qml/navigation/StackView.qml` | Probably intended. Record only; revisit if hardware check H3 shows it is felt (not yet done). Seen in the reference migration (bigscreen-remote #24): it also applies to a pop the application makes itself, so a Back pressed just after a page saves and returns is lost |

## Project level

| # | Observation | Evidence | Possible proposal |
|---|---|---|---|
| 12 | No automated tests in the repository | Read: no `autotests` or `tests` directory; `BUILD_TESTING` builds nothing | Offer the small Qt Quick Test file used for the import proof (focus, OK, Back, dialog) as a first test, if the maintainers want one. It was written for the suite and would be offered under the library's licence by the owner |
| 12a | Controls report no accessible name or role unless an assistive technology is active, which makes them untestable in an offscreen run | Measured in run 2: `ButtonDelegate` with a `text`, `Accessible.name` empty, role 0 | Qt behaviour, not the library's. Record only |
| 12b | An installed module can be identified only by `kde-qmlmodule.version` (0.1.0) and, for the Qt it was built for, by the major.minor in the plugin's Qt metadata note. Neither says which commit it is or the Qt patch level | Read and used in plasma-bigscreen-suite #29, whose `doctor` adds a `BUILD-INFO` file to private builds for that reason | Record only. A version that moves with releases would be enough once there are releases |
| 13 | No statement of API stability, one tag (0.1.0), module version fixed at 1.0 | Read: `CMakeLists.txt`, tags | Ask what consumers outside KDE should pin: tags, or commits. No proposal |
| 14 | `ColorSchemeManager` is created by `ApplicationWindow` and applies Breeze Dark outside Plasma, writing a `UiSettings` group to the application's configuration | Read: `src/colorschememanager.cpp`. Measured: nothing was written when only delegates and handlers were used | A property or environment variable to leave the colour scheme alone, for hosts that theme themselves |
| 15 | `SwitchDelegate`, `TextDelegate` and `ComboBoxDelegate` each repeat `ButtonDelegate`'s content layout | Read: the four files in `src/qml/delegates/` | A shared private content item. Maintainers' call; low value to the suite |
| 16 | The shell's private `org.kde.bigscreen` module still has its own copies of the controls the library was derived from; no file in `plasma-bigscreen` (master `17c93d4`, Plasma/6.8 `3ef6d4a`) imports the library yet | Measured by search in both branches | Not a proposal. It tells the suite that the private module will stay for some time, and that it will go eventually |

## What the suite could offer, if asked

- Results on a television with real remote controls (CEC and air-mouse): which keys each sends, which is why items 1 and 2 exist.
- A consumer's view of using the types for behaviour only, with replaced `background` and `contentItem`: where that works (delegates, buttons) and where it does not (views, page, dialog).
- A report of adopting four types (`StackView`, `BackHandler`, `ButtonDelegate`, `Button`) under an application's own look with pictures identical before and after, and what had to be set to get there (`containmentMask`, insets, the replaced control's paddings), once bigscreen-remote #24 has been reviewed and checked on hardware. It is a draft today. Its pictures are identical for 38 states at three sizes.
- A report that the public `DelegateBackground` draws pixel for pixel what the shell's private one drew for an unchecked item, at three sizes (bigscreen-bridge #35, a draft), which is what an application leaving the private `org.kde.bigscreen` module needs to know.
- A report of `BackHandler` used alone from a PySide6 application in a Flatpak (couchside #43, a draft), including that Escape with Shift or Ctrl held counts as Back.
- A build recipe for a system without the development packages (dependencies document), which shows what the configure step needs that the README does not mention (gettext, for instance).

## Not opportunities

- Anything about the library's look. The suite keeps its own; upstream's is upstream's.
- Requests that would make the library lighter in dependencies (dropping Kirigami or KColorScheme). It is a KDE library and that is its design.
