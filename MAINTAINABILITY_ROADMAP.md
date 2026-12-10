# Maintainability roadmap

1. Land the independent correctness fixes after their required checks and human review. Prioritize checksum handling and uninstall recovery. Verify the guest-search change independently of the Python metadata fix.
2. Resolve the upstream packaging dependency findings with evidence from the package actually shipped. Track Electron build tools separately from the overlay. The organization needs a supported dependency-update owner and release-provenance decision.
3. Exercise the old/new compatibility pairs with the greatest real drift. Begin with the HA integration and bridge, then bridge and interruption clients. Keep matrix entries for apps separate from interoperability claims. Preserve a reference setup by recording runtime versions and hardware characteristics with the result.
4. Test one upstream Bigscreen UI settings page on a real remote. Review accessible roles, localizable strings, focus history and active/inactive overlays before copying the approach to another app. A shared runtime library is a new release obligation and needs evidence of net benefit.
5. Keep onboarding per repository concise. Couchside's Agents.md opens with a historical product prompt that asks implementers to choose a language even though the app is already PySide6. Move historical decisions into design history and lead with the current bootstrap and focused test command. The umbrella architecture inventory needs an explicit historical label or a link to the revisioned assessment.
6. Ask rights holders to review redistribution terms for bigscreen-remote and stremio-tv. Both lacked a tracked top-level license text in the inspected trees; Stremio's declared MIT text has since been added (#56) and the owner licensed Remote under MIT (#23, LRS-13). Preserve authorship and obtain the correct text and notices from maintainers. Code generation history does not establish provenance or permission to relicense.

## Maintenance burden

There are five independently updating TV services, an umbrella updater, a separately versioned HA integration, and four applications with different distribution models. Linux/Qt updates, a moving CI dependency and two architectures make maintenance a recurring assignment. A practical planning estimate is one maintainer-day to review these small fixes and several engineer-days for the first supported-image and hardware pass. This excludes any toolkit migration, Electron toolchain major upgrade and exhaustive source review. Ongoing effort depends on release cadence and who owns physical regression testing.

## Second-pass review order and remaining effort

Review Bridge #27 and Flimmer #7 as security fixes, alongside the earlier checksum PRs. Remote #15, Assist #19, Glance #12 and Ambient #15 share the uninstall failure pattern but can release independently. For Flimmer's complete Qt 6.8.2 test suite, land its build correction (#8) and header fixture correction (#9) before repeating the origin-security suite (#7); the production fixes themselves have no cross-release dependency.

Eight additional PRs increase the review queue without introducing a shared runtime or dependency migration. Allow roughly one to two maintainer-days for review/revalidation of this batch, plus several engineer-days for the first supported-image and physical regression pass. This is a planning estimate, not measured effort. Exhaustive source review, dependency/toolchain remediation, distribution packaging and hardware coverage are still substantial work. Rights-holder licensing decisions and ownership of recurring hardware testing remain outstanding.

## Bigscreen UI adoption

Item 4 above now has a plan: [BIGSCREEN_UI_MIGRATION_PLAN.md](BIGSCREEN_UI_MIGRATION_PLAN.md). It names Remote Settings as the page to test on a real remote, lists the checks ([BIGSCREEN_UI_TESTING.md](BIGSCREEN_UI_TESTING.md), H1 to H10) and keeps the present look. The repeated settings window of Glance, Ambient and Assist described under "Maintenance burden" is not reduced by the library; see the plan, step 5 and decision D2.
