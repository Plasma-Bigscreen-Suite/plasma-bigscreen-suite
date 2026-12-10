# Dependency remediation and compatibility evidence

## Stremio coverage tooling: LRS-09

The current root lock initially reported four moderate npm audit entries in c8/test-exclude/glob/minimatch. [PR #55](https://github.com/Plasma-Bigscreen-Suite/stremio-tv/pull/55) keeps c8 12 and narrowly selects glob 15.0.0 and minimatch 11.0.10 under test-exclude. This matches the already-used VacuumTube fork-tooling resolution rather than introducing another coverage runner.

After npm ci, npm audit --package-lock-only --ignore-scripts reports zero findings for this lock. The existing suite passed 83 unit and 472 browser/component tests. Compared globSync discovery with an untouched default-branch install using the same includes: all 30 source paths match. Cobertura output and the combined 100% CI gate remain in use. No production dependency changes were proposed. All required native/build checks subsequently passed and PR #55 merged as fa19c4de3a1436e2f19cf3429f0584623c436d81.

## VacuumTube packaging tar: LRS-08

The original app lock reports one high and eleven moderate npm audit entries. The fork tooling lock is independent of it. A narrowly pinned tar 8.1.5 experiment removed the high entry and built both a Linux ARM64 unpacked application and a real tar.gz artifact through electron-builder. All 146 existing npm tests also passed.

That was not enough. Running the installed node-gyp's real header download failed with TypeError: extract needs input or file. node-gyp pipes a response into tar.extract(options), while tar 8 requires an explicit input or file. The original lock downloaded, checksum-checked and extracted the same class of Node headers successfully. The unsafe override and its lock edits were discarded and were not pushed or merged.

The registry recheck found node-gyp 13.1.0 still declaring tar ^7.5.7, and the current @electron/rebuild 4.2.1 declaring node-gyp ^12.2.0. Replacing only the parent version does not establish tar-8 compatibility. LRS-08 is blocked on a compatible, validated upstream path; this is a demonstrated API blocker rather than a request for permission to force a major override. Eleven moderate app-lock entries also remain, and forcing broad major overrides has not been accepted as remediation.

## Root packaging validation: LRS-29

The required VacuumTube fork report originally installed only bigscreen/tooling. A root dependency-lock proposal could pass it without exercising node-gyp or Electron packaging. [PR #7](https://github.com/Plasma-Bigscreen-Suite/VacuumTube/pull/7) adds a required PR matrix for root manifest/workflow changes: Linux, Windows and macOS download/check/extract real Node headers and build an unpacked application without publishing or signing discovery. Linux and Windows passed; the macOS job never got a runner, the required report failed, and the PR merged anyway (R6-18 in [AUDIT_TRACKER.md](AUDIT_TRACKER.md)). No dependency version changed in that CI fix.

## Python fixture constraint

The PyPI metadata recheck on 8 December 2026 still identifies pytest-homeassistant-custom-component 0.13.375 as the current release, with an exact Home Assistant 2026.10.4 dependency. That HA fixture pins Pillow 12.3.0. Current Home Assistant and Pillow releases are newer, but a forced Pillow or HA override would invalidate the supported fixture combination. Keep that test-lock finding separate from a user's production HA installation. The real-bridge integration suite uses its own HA lock. No unsupported fixture override was applied.

## Reading the results

These are dated package-lock and compatibility observations, not a claim that all OS, Qt, Electron, Flatpak or transitive dependencies are vulnerability-free. Record source and artifact revisions separately, keep runtime dependencies distinct from test/build dependencies, and retest the actual consumer of an upgraded dependency. A green suite that does not install the changed dependency graph is insufficient evidence.
