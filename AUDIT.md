# V E L U N E engineering audit

The intended independent brand is **V E L U N E**. Current public READMEs use **Velune**. This supersedes the earlier Living Room Suite name; existing `LRS-xx` finding IDs remain stable so open PR references keep working.

The first inspection covers all twelve accessible organization repositories at the revisions in [REPOSITORY_ASSESSMENT.md](REPOSITORY_ASSESSMENT.md). The audit is open. Repository inventory is complete. Exhaustive source, native packaging, accessibility, advisory and hardware validation are outstanding. There was no production HA or television access.

## Verification round, 10 December 2026

An independent verification round re-checked the audit repository by repository. For each merged audit fix it read the diff, decided whether the finding was real and the root cause fixed, and re-ran the regression test with the production change reverted. It then checked the reports' claims and looked for defects the earlier passes missed, opening one focused pull request per reproduced defect, regression test first.

Every merged fix's regression test genuinely fails without the fix (LRS-27 and LRS-28 are specific to Qt 6.8.2 and do not reproduce on Qt 6.11). Two fixes left a hole in the same area: LRS-25 still lets Flimmer's callers choose playlist credentials by host only (R6-06), and LRS-30 introduced a shutdown hang in the remote's sleep watcher (R6-09). Severities were re-rated: of the eight High items, LRS-20, LRS-25 and LRS-26 stand; LRS-01 and LRS-02 are Medium, LRS-08 and LRS-19 Low/Medium and LRS-17 Low. The earlier passes never built or ran Glance or Ambient beyond installer harnesses, and did not examine several attack surfaces, including Ambient's Immich redirects, Glance's install rollback, Stremio's native bridge and Couchside's guest WebSockets. The round recorded 21 new findings, R6-01 to R6-21; 20 have pull requests and R6-02 needs a decision. Eleven items need the owner's decision: R6-02 and R6-D1 to R6-D10. The most serious are R6-02 (a rogue mDNS announcement can redirect Home Assistant's bearer token) and R6-05 (a Glance release whose service does not start stays installed without rollback). All are in [AUDIT_TRACKER.md](AUDIT_TRACKER.md).

Corrections to the earlier reports:

- [VacuumTube #7](https://github.com/Plasma-Bigscreen-Suite/VacuumTube/pull/7) (LRS-29) did not pass on three platforms: the macOS job never got a runner, the required report failed and the PR merged anyway; VacuumTube main has no branch protection (R6-18).
- The umbrella's `update` did not take the state lock (R6-04), and its integration tests cover only a release that fails its health check before the switch; switching back is tested at component level with a monkeypatch.
- Couchside's signing-key check was bypassable (R6-03). Ambient's redirect policy, Glance's staged activation, Stremio's native-browser boundary and Couchside's guest endpoints were reported as reviewed but missed R6-14, R6-05, R6-12 and R6-13, and R6-20 respectively.
- Glance, Ambient and Flimmer build and test on KDE neon with Qt 6.11; the earlier "stopped at Qt6 discovery" was the audit host. The bridge's real-HA integration test replaces much of the config flow with mocks.
- HARDWARE_VALIDATION.md records opening the live TV microphone, which plasma-assist's contributor rules forbid; the owner should confirm that was authorized. Version numbers in REPOSITORY_ASSESSMENT.md are a historical snapshot.

Recommended merge order: security first ([suite #23](https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/pull/23), [ha-bigscreen-bridge #23](https://github.com/Plasma-Bigscreen-Suite/ha-bigscreen-bridge/pull/23), [filmmer #10](https://github.com/Plasma-Bigscreen-Suite/filmmer/pull/10), [ambient #19](https://github.com/Plasma-Bigscreen-Suite/plasma-ambient/pull/19), [stremio-tv #57](https://github.com/Plasma-Bigscreen-Suite/stremio-tv/pull/57), [#58](https://github.com/Plasma-Bigscreen-Suite/stremio-tv/pull/58)); then reliability ([glance #16](https://github.com/Plasma-Bigscreen-Suite/plasma-glance/pull/16), [remote #21](https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote/pull/21), [#22](https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote/pull/22), [bridge #30](https://github.com/Plasma-Bigscreen-Suite/bigscreen-bridge/pull/30), [glance #17](https://github.com/Plasma-Bigscreen-Suite/plasma-glance/pull/17), [suite #24](https://github.com/Plasma-Bigscreen-Suite/plasma-bigscreen-suite/pull/24), [filmmer #11](https://github.com/Plasma-Bigscreen-Suite/filmmer/pull/11), [#12](https://github.com/Plasma-Bigscreen-Suite/filmmer/pull/12)); then the rest. Merge [bridge #31](https://github.com/Plasma-Bigscreen-Suite/bigscreen-bridge/pull/31) before [ha-bigscreen-bridge #24](https://github.com/Plasma-Bigscreen-Suite/ha-bigscreen-bridge/pull/24). Do not merge [couchside #37](https://github.com/Plasma-Bigscreen-Suite/couchside/pull/37) before it is rebased.

## Findings that changed code

The umbrella could lose ownership records after an uninstall failure, and its pin-generation workflow could fall back to downloaded bytes after a temporary checksum-server error. Both failed controlled regressions before repair. Couchside's declared Python floor prevented an advertised source install, and its guest search could evict newly returned tracks. Three test defects affected the reliability of results in the umbrella, VacuumTube and Stremio TV. Each has its own branch and PR. [AUDIT_TRACKER.md](AUDIT_TRACKER.md)

## System findings

The existing design already assigns responsibilities to distinct owners. The bridge coordinates control and interruption receipts. Glance, Ambient and Assist have different rendering and lifecycle constraints. A new common service or a monorepo would introduce another compatibility dependency. The better initial reuse targets are ordinary settings and focus navigation, for which KDE now supplies controls. [ARCHITECTURE_REVIEW.md](ARCHITECTURE_REVIEW.md) · [UPSTREAM_REUSE.md](UPSTREAM_REUSE.md)

The tested set describes one core service combination alongside separately pinned applications. It cannot establish interoperability after every independent nightly update. CI also consumes moving shared workflow references. Keep exact source revisions and distinguish checks against real peers from those against fakes. [TESTING_GAPS.md](TESTING_GAPS.md) · [SECURITY_REVIEW.md](SECURITY_REVIEW.md)

The profile already identifies the project as independent. Cosmetic naming can progress without changing bus, unit, distribution or storage identifiers. Licensing and upstream attribution require a rights-holder decision where repository terms are incomplete. [REBRANDING_MIGRATION.md](REBRANDING_MIGRATION.md) · [MAINTAINABILITY_ROADMAP.md](MAINTAINABILITY_ROADMAP.md)

## Installation and release evidence

The umbrella's normal test suite builds its piped bootstrap and, in a temporary installation, checks that a release failing its health check is not switched to; switching back is tested only at component level with a monkeypatch. It tests existing installations, checksum rejection, unavailable assets and the release health command. The state lock serializes the commands that take it; `update` did not take it (R6-04 in [AUDIT_TRACKER.md](AUDIT_TRACKER.md)). Manual update can enqueue component-owned systemd jobs, so the umbrella lock alone cannot prove exclusion across every updater. A missing bridge uninstaller prints manual removal instructions. Per-component uninstaller behavior varies by release.

Still to validate are interrupted component download or activation under disk exhaustion, a kill during a full uninstall, a user home with spaces in systemd ExecStart, a real update during playback, prolonged network loss and two concurrently active updater generations. Record which release remains executable, which user data survives and whether the next normal command succeeds. Merely reporting a failed health check does not prove recovery.

## Current merge authorization and third pass

The owner authorized merging audit fixes after CI on 8 December 2026. Twenty original code PRs merged after their checks passed. Stremio dependency PR #55 and VacuumTube packaging-CI PR #7 also passed and merged, bringing the total to 22 code/CI PRs. Stremio license-notice PR #56 passed its first head; after #55 merged, its branch was updated to satisfy the repository's current-base requirement and must pass checks again. Unrelated Flimmer feature PRs #4 and #6 were left for their existing review process. No protection was bypassed or release manually published.

A fresh combined run on merged umbrella main passed 682 tests with 100% line coverage. Stremio's dependency fix passed 83 unit and 472 browser/component tests, removed its four moderate audit entries and preserved the same 30 discovered source files. A forced VacuumTube tar 8 override removed the high alert but broke real node-gyp header extraction, so it was discarded. The new packaging gate passed on Linux and Windows with the supported lock; its macOS job never got a runner and the required report failed (R6-18). Details: [DEPENDENCY_REVIEW.md](DEPENDENCY_REVIEW.md).

Stremio's existing MIT declarations now have a reviewed notice-remediation PR and an actual packaged-file CI check. Remote still needs an owner's license decision, and complete binary notices/corresponding-source verification remains open: [LICENSE_REVIEW.md](LICENSE_REVIEW.md). No lab target was supplied and no physical tests passed: [HARDWARE_VALIDATION.md](HARDWARE_VALIDATION.md) records the lab procedures and evidence needed. The audit now tracks 29 findings, including LRS-29 for the packaging-CI gap.

The sections below preserve earlier snapshots; the tracker and this section give the current state.

## Existing PR review, 8 December 2026

Before the second pass, the organization had 15 open PRs: 13 audit drafts (including this report) and two earlier Flimmer feature PRs. The audit PR diffs and latest head-commit CI runs were inspected again. All 13 audit heads had successful CI, including the three previously recorded as awaiting CI. Both Flimmer heads had successful Build runs. This is hosted evidence from those commits, not a new local execution or hardware certification. Full source and hardware audit work remains open.

At that snapshot GitHub reported the seven umbrella PRs as mergeable but behind main, which now includes commit 23beaa6, Adopt Velune project branding. This report branch incorporates that commit. The eight other PRs have no overlapping change with this documentation update. Existing fixes remain in their original PRs. At that earlier snapshot, audit PRs remained drafts for human review; the inspected shared auto-merge job is restricted to Dependabot and its audit-PR runs were skipped. See [AUDIT_TRACKER.md](AUDIT_TRACKER.md) for the findings and current CI links.

## Second source and failure-injection pass, 8 December 2026

The next pass refreshed all twelve default-branch checkouts and reviewed the scopes listed in REPOSITORY_ASSESSMENT.md. It confirmed eight additional findings and opened eight focused draft PRs. Four component uninstallers ignored failed service stops and then deleted their own retry path. Flimmer disclosed credentials across HTTP origins, failed to compile a recorder target on Qt 6.8.2, and had case-sensitive authentication fixtures. Bridge checked revocation at connection time but continued serving an already-connected revoked client.

The new security PRs are [Bridge #27](https://github.com/Plasma-Bigscreen-Suite/bigscreen-bridge/pull/27) and [Flimmer #7](https://github.com/Plasma-Bigscreen-Suite/filmmer/pull/7). The latter covers both active-server fallback on another port and explicit credentials following a redirect. Synthetic credentials and loopback servers were used; no real credentials or production installations were accessed. Each finding's regression failed before its fix.

Local validation passed 905 Bridge unit/component tests, 57 Remote installer tests without skips as an unprivileged user, 55 Assist installer tests, 28 Glance and 27 Ambient Qt Test results, and all 14 Flimmer CTest targets with its three independent fixes applied together. These are scoped behavioral results, not full application, Flatpak, Wayland or hardware certification. Remote #15, Assist #19, Glance #12, Ambient #15 and Bridge #27 also passed their hosted checks. Other new PR checks are linked in the tracker and may still be running.

Prioritize the two new security fixes alongside the existing checksum and recovery fixes. The four component uninstall changes can land independently. For a complete Qt 6.8.2 Flimmer test run, apply the recorder build fix (#8), the fixture fix (#9), then the credential fix (#7). Their production changes do not depend on simultaneous release. At the end of that second-pass snapshot, no audit PR had been merged; the third-pass merge results above supersede that state.

## Live hardware review and fourth source finding

After the report merged, the owner supplied SSH access to the TV. Non-disruptive inspection confirmed service/D-Bus readiness, current CEC ownership and a held sleep inhibitor. Forced hardware-frame decode of synthetic H.264 and HEVC Main10 clips passed on the Radeon 680M with 48 and 24 frames respectively and zero errors. This evidence uses the host FFmpeg and does not certify the Flatpak decoder, visible HDMI output, audio restoration or repeated suspend. See [HARDWARE_VALIDATION.md](HARDWARE_VALIDATION.md) for versions, boundaries and observed DNS/updater and historical launch failures.

The review reproduced LRS-30 in isolated tests: slow resume recovery prevents processing of another suspend signal and delays reacquiring the sleep inhibitor. Remote #16 passed CI and merged as 3e5eb79f5c56589907fef4dcd8d67e0aa6705b8c, fixing the lifecycle; two new tests failed before repair and the full 901-test suite passed afterward at 100% line coverage. The tracker now has 30 findings: eight High, sixteen Medium and six Low. Stremio #56 and the previous report #14 have since passed CI and merged. The supplied TV was not manually updated or restarted by this pass.

## Controlled live interruption results

After the owner authorized playback interruption, Glance 0.5.5 passed passive/fullscreen ownership and cleanup checks. A real Stremio player paused for fullscreen Glance and resumed on dismissal; overlapping Glance/Assist-owner Bridge holds prevented resume until the last hold ended. Both cases restored the original paused state. One CEC TV standby/wake cycle restored reported power on and source self. Assist's local microphone test emitted levels only while open and never enabled streaming to HA. Details and remaining limits are in [HARDWARE_VALIDATION.md](HARDWARE_VALIDATION.md).

PC suspend was not attempted: RTC wake is not writable and network wakeup is disabled. A usable wake path or someone at the PC is still needed. No additional defect was inferred from the passing controlled cases. The preceding hardware report passed CI and merged as umbrella #18; Remote #16 is also merged. The wider audit remains open.
