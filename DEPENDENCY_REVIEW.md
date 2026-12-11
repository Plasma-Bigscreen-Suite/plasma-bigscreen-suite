# Dependency remediation and compatibility evidence

## Stremio coverage tooling: LRS-09

The current root lock initially reported four moderate npm audit entries in c8/test-exclude/glob/minimatch. [PR #55](https://github.com/Plasma-Bigscreen-Suite/stremio-tv/pull/55) keeps c8 12 and narrowly selects glob 15.0.0 and minimatch 11.0.10 under test-exclude. This matches the already-used VacuumTube fork-tooling resolution rather than introducing another coverage runner.

After npm ci, npm audit --package-lock-only --ignore-scripts reports zero findings for this lock. The existing suite passed 83 unit and 472 browser/component tests. Compared globSync discovery with an untouched default-branch install using the same includes: all 30 source paths match. Cobertura output and the combined 100% CI gate remain in use. No production dependency changes were proposed. All required native/build checks subsequently passed and PR #55 merged as fa19c4de3a1436e2f19cf3429f0584623c436d81.

## VacuumTube packaging tar: LRS-08

The original app lock reports one high and eleven moderate npm audit entries. The fork tooling lock is independent of it. A narrowly pinned tar 8.1.5 experiment removed the high entry and built both a Linux ARM64 unpacked application and a real tar.gz artifact through electron-builder. All 146 existing npm tests also passed.

That was not enough. Running the installed node-gyp's real header download failed with TypeError: extract needs input or file. node-gyp pipes a response into tar.extract(options), while tar 8 requires an explicit input or file. The original lock downloaded, checksum-checked and extracted the same class of Node headers successfully. The unsafe override and its lock edits were discarded and were not pushed or merged.

The registry recheck found node-gyp 13.1.0 still declaring tar ^7.5.7, and the current @electron/rebuild 4.2.1 declaring node-gyp ^12.2.0. Replacing only the parent version does not establish tar-8 compatibility. LRS-08 is blocked on a compatible, validated upstream path; this is a demonstrated API blocker rather than a request for permission to force a major override. Eleven moderate app-lock entries also remain, and forcing broad major overrides has not been accepted as remediation.

## Root packaging validation: LRS-29

The required VacuumTube fork report originally installed only bigscreen/tooling. A root dependency-lock proposal could pass it without exercising node-gyp or Electron packaging. [PR #7](https://github.com/Plasma-Bigscreen-Suite/VacuumTube/pull/7) adds a required PR matrix for root manifest/workflow changes: Linux, Windows and macOS download/check/extract real Node headers and build an unpacked application without publishing or signing discovery. Linux and Windows passed; the macOS job never got a runner, the required report failed, and the PR merged anyway (R6-18 in [AUDIT_TRACKER.md](AUDIT_TRACKER.md)). [PR #9](https://github.com/Plasma-Bigscreen-Suite/VacuumTube/pull/9) fixed the runner allocation; the matrix then passed on all three platforms, and the owner kept it as it is (R6-D10). No dependency version changed in that CI fix.

## Python fixture constraint

The PyPI metadata recheck on 8 December 2026 still identifies pytest-homeassistant-custom-component 0.13.375 as the current release, with an exact Home Assistant 2026.10.4 dependency. That HA fixture pins Pillow 12.3.0. Current Home Assistant and Pillow releases are newer, but a forced Pillow or HA override would invalidate the supported fixture combination. Keep that test-lock finding separate from a user's production HA installation. The real-bridge integration suite uses its own HA lock. No unsupported fixture override was applied.

## Reading the results

These are dated package-lock and compatibility observations, not a claim that all OS, Qt, Electron, Flatpak or transitive dependencies are vulnerability-free. Record source and artifact revisions separately, keep runtime dependencies distinct from test/build dependencies, and retest the actual consumer of an upgraded dependency. A green suite that does not install the changed dependency graph is insufficient evidence.

## Update, 10 December 2026

**LRS-08.** The blocker above was stale by the verification round: node-gyp 13.2.0 accepts tar 8. [VacuumTube PR #8](https://github.com/Plasma-Bigscreen-Suite/VacuumTube/pull/8) moves packaging tar, node-gyp and minimatch to patched versions through overrides in package.json, removing the high advisory. Its packaging check passed on Linux, Windows and macOS (macOS after #9), and it merged on 10 December 2026. Ten moderate entries remain, all in development dependencies (`npm audit --omit=dev` reports none). Whether to keep the overrides or send them upstream is not decided (R6-D10). The packaged runtime has not been reviewed after the upgrade.

**R6-D3, bigscreen-bridge runtime lock.** The TV's installer pip-installed runtime version ranges with no lock or hashes. [bigscreen-bridge PR #32](https://github.com/Plasma-Bigscreen-Suite/bigscreen-bridge/pull/32) installs them from a hashed lock with `--require-hashes`; the owner approved it as it is and it merged on 10 December 2026. Dependabot does not regenerate these uv-compiled locks, so a runtime dependency bump, security bumps included, now fails CI (`tests/unit/test_runtime_lock.py`) until someone regenerates `requirements-tv.txt` with the command that failing test prints; the owner accepted that. The first real install from the lock on a television is still to be seen. Related (Low): the bridge README says Dependabot keeps the requirements locks up to date, but its only pip PR ([#17](https://github.com/Plasma-Bigscreen-Suite/bigscreen-bridge/pull/17)) left `requirements-test.txt` at ruff 0.17.5 while `pyproject.toml` and `requirements-test.in` say 0.17.6.

## Bigscreen UI

A new run-time dependency is proposed for two screens (Remote Settings, Bridge Status): KDE's Bigscreen UI library, which needs Qt 6.11 and KDE Frameworks 6.14 or newer and is not yet packaged for the KDE neon user edition. The pin, the sources in order of preference, the Qt ABI notes, the behaviour when it is absent and the tested versions are in [BIGSCREEN_UI_DEPENDENCIES.md](BIGSCREEN_UI_DEPENDENCIES.md). No service depends on it. As implemented in drafts that are not merged (plasma-bigscreen-suite #29, bigscreen-remote #24): the pin is the `[libraries.bigscreen-ui]` table in `versions.toml`; `doctor` and `install` warn, never fail, when an installed screen's QML imports the module and no fitting copy is found; the screen shows a message instead of opening. Two things the proposal did not foresee: a repository whose CI builds the library holds a copy of the pinned commit (Remote's `scripts/ci-ui-setup.sh`), kept equal to the pin by hand; and CI for an adopted screen cannot run on Ubuntu 24.04 (Qt 6.4), so Remote's `ui` job moved to a Fedora 45 container pinned by digest.
