# KDE and Qt reuse

Inspected KDE libraries/bigscreen-ui at ef7d939b8de6485ae2a64a7bce21182cd7991df6. Its src/CMakeLists.txt exports org.kde.bigscreen.ui 1.0. The module depends on Qt Quick, KDE CoreAddons, Kirigami and KF6 ColorScheme. Upstream supplies navigation, media delegates, dialogs, a text field, settings delegates and C++ key/back handlers. Import availability must be checked in each supported runtime.

| Application | Candidate first change | Preserve and validate |
|---|---|---|
| Flimmer | Already imports Bigscreen UI. Evaluate the canonical library against gitlink b5ad9c098a68 before changing the submodule URL or packaging. CMake supports external and bundled variants. | Preserve TV guide and player overlays. Compare both variants and open fork PRs before changing focus behavior. |
| Couchside | Prototype one list row or settings action against ButtonDelegate, MediaCard or Dialog. FocusButton, FocusRing, ActionSheet and MediaCardItem show concrete overlap. | Keep Sendspin timing, lyrics, artwork and guest QR. Confirm module in the KDE 6.11 Flatpak runtime on both supported build targets before increasing dependencies. |
| Remote | ui/Page.qml parses English hint strings and handles Back. Try a settings page using upstream Page and back handling. | Retain per-device key capture, status and backend actions. Translate labels independently of the input mapping. |
| Glance and Ambient | Both Settings.qml files route all keys to controllers, restore text-entry focus and scale using height/1080. Compare a single settings subsection with SwitchDelegate and Dialog. | Keep compositor surface roles, passive input regions, camera playback and overscan. Verify key repeats, keyboard dismissal and returning focus to the original row. |
| Assist | Evaluate only ordinary settings controls in the Qt overlay project. | Keep transparent voice feedback, microphone indicators and audio interaction semantics. |
| Stremio and VacuumTube | Existing web/Chromium and Electron navigation is intrinsic to their interfaces. | Keep their rendering architecture. Test D-pad reachability and accessible labels in their existing UI frameworks. |
| Bridge, HA, umbrella, profile | Backend, platform-native HA entities, CLI and documentation. | No graphical toolkit dependency is justified for these interfaces. |

For a pilot, verify all actions using only arrows, OK and Back, a visible focus indicator under dark and light themes, accessible names/roles, large font settings, translated text expansion, 1080p and 4K with overscan. Run a Wayland session and a screen reader. There is no recorded pass for these checks in this audit. A minimal focus-return or key-repeat defect reproducible in an upstream example is a candidate for KDE. Suite-specific interruption policy stays in the bridge.

## Newly confirmed Flimmer fixes

The HTTP-origin credential boundary and the incomplete QNetworkReply getter are candidates for review by Flimmer's upstream maintainers after the fork PRs are reviewed. They correct shared Qt networking/build behavior and do not require Bigscreen UI changes. The HTTP fixture repair preserves actual credential-value and playback assertions across Qt versions. No upstream PR, message or new maintenance obligation has been created by this audit.

## LRS-12 first implementation PR

[Glance #13](https://github.com/Plasma-Bigscreen-Suite/plasma-glance/pull/13) pilots Qt Quick
Controls Basic TextField in the existing text-entry page. This uses Qt's placeholder/editor and
accessible editable-text interface while keeping the tested controller's key routing, Save/Cancel,
focus return and on-screen-keyboard policy. QuickControls2 is declared explicitly at configure
and link time. It introduces no KDE Frameworks dependency, consistent with Glance's build rules.
The existing TV focus outline and layout remain application-owned.

This deliberately starts with one ordinary editor, not a new shared settings service. Offscreen
editor tests and accessibility interface assertions are part of the PR; physical remote,
screen-reader and deployed input-method checks remain required before extending it to the other
settings surfaces. LRS-12 remains open until broader adoption and runtime parity are validated.
