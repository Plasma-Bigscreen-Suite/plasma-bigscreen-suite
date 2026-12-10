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

## LRS-12 implementation across all five applications

The first Glance pilot is now accompanied by implementation PRs for all four other repositories. All five merged on 10 December 2026.
Use the existing Qt platform controls rather than adding a shared runtime service or imposing a
new toolkit on an application that already uses Qt Quick Controls.

| Application | Implementation PR | Reuse and regression evidence |
|---|---|---|
| Glance | [#13](https://github.com/Plasma-Bigscreen-Suite/plasma-glance/pull/13) | Standard TextField replaces raw editor/placeholder; accessible role/name and existing keyboard tests. 45 target Qt Test results passed; required CI passed. |
| Ambient | [#16](https://github.com/Plasma-Bigscreen-Suite/plasma-ambient/pull/16) | Same standard editor, field labels and secret masking; 47 settings-controller/window results passed. |
| Assist | [#20](https://github.com/Plasma-Bigscreen-Suite/plasma-assist/pull/20) | Same standard editor with retained font, focus/OSK policy and password state; all 14 settings-view results passed. |
| Remote | [#17](https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote/pull/17) | Keep existing TextField, label it and replace the hand-built Save rectangle/mouse handling with Qt Button; eight Qt results and 901 Python tests at 100% coverage passed. A required UI CI job is added. |
| Couchside | [#37](https://github.com/Plasma-Bigscreen-Suite/couchside/pull/37) | Keep Qt TextField and share its repeated keyboard/Enter policy between settings and search; stable field labels and secret accessibility; all 85 QML component tests passed. The verification round found that it broke Settings once combined with the main of the time; it was repaired (main merged in, accessible names added to the two fields that lacked them, plus a test that every settings editor has its own name) and then merged (AUDIT_TRACKER.md, LRS-12). |

New label regressions failed on the old editors before repair. Native tests ran offscreen with
private buses/home/XDG paths on the supplied TV development stack; Couchside used a separate
Python/PySide environment and fake controller. No installed service, configuration, secret or
playback state changed in this pass. Each PR carries its own hosted CI and packaging evidence.

Application controllers still own validation and domain-specific navigation. Physical remote,
deployed input-method and screen-reader checks remain necessary before declaring full runtime
and accessibility parity. LRS-12 stays open while rollout validation on a television remains outstanding; a passing
source test is not a physical remote/screen-reader pass.
