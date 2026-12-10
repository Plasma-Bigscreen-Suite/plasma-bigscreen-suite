# Licensing inventory and remaining work

This inventory records the declarations found in the source trees. A project license file is not a certificate that every asset or distributed dependency satisfies its own terms. No upstream license or existing copyright notice was changed.

| Repository | Declaration inspected | Outcome |
|---|---|---|
| plasma-bigscreen-suite | Root MIT license | Keep existing grant; this report has the same repository terms |
| bigscreen-bridge | Root MIT license | Present |
| ha-bigscreen-bridge | Root MIT license | Present |
| plasma-glance | Root MIT license | Present |
| plasma-ambient | Root MIT license | Present; scenic/photo license and visible-credit rules are a separate content boundary |
| plasma-assist | Root MIT license | Present |
| couchside | Root GPLv3 text; pyproject declares GPL-3.0-or-later | Preserve GPL terms and third-party/runtime notices |
| VacuumTube | Root MIT license, upstream copyright 2025-2026 shy | Preserve upstream authorship and fork attribution; no license change |
| filmmer | Per-file SPDX expressions and LICENSES texts for GPL-2.0-only, GPL-3.0-only, LicenseRef-KDE-Accepted-GPL, BSD-2-Clause, MIT, CC0-1.0 and CC-BY-SA-4.0 | Keep the existing REUSE/per-file system; do not replace it with a blanket license |
| stremio-tv | package.json and AppStream both declare MIT; no original root license file | PR #56 supplies the declared text and ships application, Nayuki and Inter notices. Finished-bundle/source compliance remains a separate check. |
| bigscreen-remote | Root MIT license and package declaration, added by [PR #23](https://github.com/Plasma-Bigscreen-Suite/bigscreen-remote/pull/23) (merged 10 December 2026) | The owner chose MIT on 9 December 2026; before that no license was declared |
| .github | Profile documentation has no explicit license declaration | Documentation license remains unspecified; this does not change the licenses of the linked projects |

## Stremio notice remediation

[Stremio TV PR #56](https://github.com/Plasma-Bigscreen-Suite/stremio-tv/pull/56) restores the already-declared MIT text, extracts Project Nayuki's existing QR-code notice from its source header, preserves the Inter font's existing SIL OFL notice and installs these with a third-party inventory under share/licenses/stremio-tv. Its Flatpak CI builds the actual bundle and compares each installed notice with its source. It grants no replacement license for third-party code.

The manifest builds FFmpeg with --enable-gpl and --enable-version3. FFmpeg's own [licensing explanation](https://ffmpeg.org/legal.html) distinguishes the default LGPL configuration from GPL-enabled builds. The installed native distribution must therefore not be described as entirely MIT-licensed. [mpv's pinned copyright inventory](https://github.com/mpv-player/mpv/blob/v0.42.0/Copyright) and [Qt WebEngine's licensing inventory](https://doc.qt.io/qt-6.10/qtwebengine-licensing.html) also apply to those components. Preserve the checked-in mpv patch and its attribution.

## Release evidence still needed

For a finished release, inventory the actual bundled libraries, Qt/Chromium runtime, fonts and other assets; retain their copyright/license notices; and associate the exact source and build modifications with the distributed binaries. The manifest pins and source repository links are useful inputs, but this pass has not verified a complete corresponding-source artifact or all notices inside the final runtime. Root MIT text alone does not close that work.

LRS-13 is resolved: the owner chose MIT for Remote and the license text merged. Stremio's finished-bundle notices and corresponding-source inventory above remain a separate check. No license was invented for the organization profile, and no upstream copyright or license was removed to make a check pass.

## Installed release boundary

Live inspection found Stremio TV 0.10.2, bundle commit ac95176e2f14b791652898b5e798ab225c54ca843aa2bbfab173a71187f7ceeb, without the new /app/share/licenses/stremio-tv directory. This is an older installed artifact, not evidence that merged #56's package-file comparisons failed. Recheck the installed notices after an ordinary release includes that change. No manual release or application replacement was performed by this audit.
