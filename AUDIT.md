# V E L U N E engineering audit

The intended independent brand is **V E L U N E**. Current public READMEs use **Velune**. This supersedes the earlier Living Room Suite name; existing `LRS-xx` finding IDs remain stable so open PR references keep working.

The first inspection covers all twelve accessible organization repositories at the revisions in [REPOSITORY_ASSESSMENT.md](REPOSITORY_ASSESSMENT.md). The audit is open. Repository inventory is complete. Exhaustive source, native packaging, accessibility, advisory and hardware validation are outstanding. There was no production HA or television access.

## Findings that changed code

The umbrella could lose ownership records after an uninstall failure, and its pin-generation workflow could fall back to downloaded bytes after a temporary checksum-server error. Both failed controlled regressions before repair. Couchside's declared Python floor prevented an advertised source install, and its guest search could evict newly returned tracks. Three test defects affected the reliability of results in the umbrella, VacuumTube and Stremio TV. Each has its own branch and PR. [AUDIT_TRACKER.md](AUDIT_TRACKER.md)

## System findings

The existing design already assigns responsibilities to distinct owners. The bridge coordinates control and interruption receipts. Glance, Ambient and Assist have different rendering and lifecycle constraints. A new common service or a monorepo would introduce another compatibility dependency. The better initial reuse targets are ordinary settings and focus navigation, for which KDE now supplies controls. [ARCHITECTURE_REVIEW.md](ARCHITECTURE_REVIEW.md) · [UPSTREAM_REUSE.md](UPSTREAM_REUSE.md)

The tested set describes one core service combination alongside separately pinned applications. It cannot establish interoperability after every independent nightly update. CI also consumes moving shared workflow references. Keep exact source revisions and distinguish checks against real peers from those against fakes. [TESTING_GAPS.md](TESTING_GAPS.md) · [SECURITY_REVIEW.md](SECURITY_REVIEW.md)

The profile already identifies the project as independent. Cosmetic naming can progress without changing bus, unit, distribution or storage identifiers. Licensing and upstream attribution require a rights-holder decision where repository terms are incomplete. [REBRANDING_MIGRATION.md](REBRANDING_MIGRATION.md) · [MAINTAINABILITY_ROADMAP.md](MAINTAINABILITY_ROADMAP.md)

## Installation and release evidence

The umbrella's normal test suite builds its piped bootstrap and checks a staged update and rollback in a temporary installation. It tests existing installations, checksum rejection, unavailable assets and the release health command. The state lock serializes participating commands. Manual update can enqueue component-owned systemd jobs, so the umbrella lock alone cannot prove exclusion across every updater. A missing bridge uninstaller prints manual removal instructions. Per-component uninstaller behavior varies by release.

Still to validate are interrupted component download or activation under disk exhaustion, a kill during a full uninstall, a user home with spaces in systemd ExecStart, a real update during playback, prolonged network loss and two concurrently active updater generations. Record which release remains executable, which user data survives and whether the next normal command succeeds. Merely reporting a failed health check does not prove recovery.

## Merge order

Review Stremio TV #54 (unverified unattended updates), umbrella #12 (release-pin integrity), #11 (uninstall recovery), #16 (launcher preservation) and #17 (interrupted downloads) first. These are independent PRs; #12 and #17 both edit fetch.py, so rerun their combined tests after either lands. The remaining fixes can be reviewed independently. The fake-readiness fix helps future CI stability without changing production contracts. Merge the documentation when maintainers agree with its evidence and scope. Reviewers retain control of merges and releases.

## Existing PR review, 8 December 2026

The organization has 15 open PRs: 13 audit drafts (including this report) and two earlier Flimmer feature PRs. The audit PR diffs and latest head-commit CI runs were inspected again. All 13 audit heads had successful CI, including the three previously recorded as awaiting CI. Both Flimmer heads had successful Build runs. This is hosted evidence from those commits, not a new local execution or hardware certification. Full source and hardware audit work remains open.

GitHub reports the seven umbrella PRs as mergeable but behind main, which now includes commit 23beaa6, Adopt Velune project branding. This report branch incorporates that commit. The eight other PRs have no overlapping change with this documentation update. Existing fixes remain in their original PRs. Audit PRs remain drafts for human review; the inspected shared auto-merge job is restricted to Dependabot and its audit-PR runs were skipped. See [AUDIT_TRACKER.md](AUDIT_TRACKER.md) for the findings and current CI links.
