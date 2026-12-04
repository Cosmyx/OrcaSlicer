# docs/cosmyx-changelogs (PR #124)

Analysed commits: `git log --no-merges origin/docs/cosmyx-changelogs --not origin/DEV origin/chore/cosmyx-foundation` (3 commits: `45cc372a75`, `a774e94212`, `bf43749ade`). Compared with `origin/DEV`, `origin/ci/cosmyx-release`, `origin/ci/cosmyx-integrate` and `v2.5.2` (`f92a7c065c`).

## Purpose

The release history lived in untracked French files at the repository root, mixing the OrcaSlicer base with the Cosmyx builds. This branch adds two versioned English files under `cosmyx-src/changelog/` (`45cc372a75`): `ORCASLICER.md`, the major OrcaSlicer changes from 2.0.0 to 2.5.2 (the base bundle 8 is rebased on), and `COSMYX.md`, the content of each Cosmyx bundle. `a774e94212` and `bf43749ade` split the Cosmyx content into bundle 8 and bundle 9 following decision 0226. Bundle 8 (`branches.json` row `bundle: 8`). Changelog slot T27 (repo).

## Parent and dependencies

- Parent: `chore/cosmyx-foundation` (PR #86), single parent. No child.
- Decision 0226 ("Cosmyx bundles 8 and 9"), cited by the T27 line and by the commits, is not on this branch: it lives in `wiki/decisions/0226-cosmyx-bundles.md` on `ci/cosmyx-integrate` (commits `8e253082d9`, `785d616ea2`). `just decisions` on this branch alone does not see it.
- No code reads the two files: `scripts/cosmyx/release/notes.py` and `cli.py` on `origin/ci/cosmyx-release` (decision 0236) build the release notes from `CHANGELOG.md` only (`CHANGELOG = "CHANGELOG.md"`, entries under `## YYYY-MM` periods, areas mapped by `AREA_TITLES`, diffed against the `CHANGELOG.md` of the previous release tag). Neither `scripts/cosmyx/release` nor `.github/workflows/cosmyx-build.yml` references `cosmyx-src/changelog`, `COSMYX.md`, `ORCASLICER.md` or bundles.

## Changes

| File | Ownership | Exact hook line / anchor |
|------|-----------|--------------------------|
| `cosmyx-src/changelog/COSMYX.md` | Cosmyx-owned (new, 248 lines) | Bundles 1 to 7: every commit of `spyder-2.3.1-7` since OrcaSlicer 2.3.1 (`f2d10a0b57`), 129 commits, oldest first, each bundle with the limit it was taken from. Bundles 8 and 9: by feature, grouped by theme ("Ported" / "Reworked from bundle N" / "New"). Bundle markers are exactly `**============== UNDER THIS, IT'S THE CONTENT ADDED BY BUNDLE <N> =========**`. Bundle 8: bundle 7 content on 2.5.2, plus the CosmoSlice name, application logos (icons, About logo, splash), install paths, and the integration and build tooling (`bf43749ade` moved these three into bundle 8). Bundle 9: the other logos, colours, dark mode, bed temperature off, physical printer dialog, CosmoCloud, plugin signing, external machines, language list, logs, GUI goldens (`a774e94212`). |
| `cosmyx-src/changelog/ORCASLICER.md` | Cosmyx-owned (new, 188 lines) | Sections exactly `## Added`, `## Changed`, `## Fixed`, `## Removed`; every bullet `- **YYYY-MM-DD** — <text>`, dated at the official release, newest first. |
| `scripts/cosmyx/tests/test_changelogs.py` | test | Both files exist; bundle markers count 1, 2, 3... with no gap; every line containing `CONTENT ADDED BY BUNDLE` matches the marker pattern; `ORCASLICER.md` sections in that order; bullets dated and newest first in each section. |
| `scripts/cosmyx/tests/test_foundation.py` | foundation data | `SLOTS_BY_AREA["repo"]`: `["T0"]` becomes `["T0", "T27"]`. |
| `wiki/decisions/0003-changelog-slots.md` | foundation data | `` - `repo`: T0. `` becomes `` - `repo`: T0, T27. `` |
| `CHANGELOG.md` | data | `<!-- cosmyx-slot: T27 -->` block opened right after the T0 entry (after the line ending `Decisions: 0001, 0002, 0003, 0004, 0005.`), before `### libslic3r`. Line ends with `Pull request: https://github.com/Cosmyx/OrcaSlicer/pull/124. Decision: 0226.` |

Files outside Cosmyx-owned folders (`git diff origin/chore/cosmyx-foundation...origin/docs/cosmyx-changelogs --stat`): none. No upstream file is touched (6 files, all under `cosmyx-src/`, `scripts/cosmyx/`, `wiki/`, `CHANGELOG.md`).

## Rebase risk zones

- No upstream hook: nothing to re-place on `v2.5.2`. `v2.5.2` has no `CHANGELOG.md` and no `cosmyx-src/`; they come with the foundation.
- Content, not text, is what can go stale: `ORCASLICER.md` stops at OrcaSlicer 2.5.2. A rebase onto a later upstream tag needs new dated bullets for that release and the "rebased on" sentence (top of `ORCASLICER.md`, and "Rebase on the latest OrcaSlicer release, 2.5.2." in bundle 8 of `COSMYX.md`) updated. Rebasing onto `v2.5.2` itself changes nothing.
- The bundle 8 / 9 split mirrors decision 0226 and the `bundle` fields of `scripts/cosmyx/integrate/branches.json` (`ci/cosmyx-integrate`); a branch moved between bundles there should move its line here too.

## Intent to preserve

- Two files: OrcaSlicer base history and Cosmyx bundle history, never mixed; English; bundle markers in the exact pattern (the test drops nothing silently).
- Bundles 1 to 7 are a frozen commit list; bundles 8 and 9 are reader-facing feature lists, not commit lists.
- `CHANGELOG.md` remains the per-change log with slots and the only source of the release notes; the bundle files are hand-written summaries, not generated from it and not read by the release tooling.

## Verification

`just test-scripts` (`test_changelogs.py`, slot checks in `test_foundation.py`); `just decisions` (on an integration that also carries `ci/cosmyx-integrate`, for decision 0226).

## Known pitfalls

- Merge/conflict rule: every slot entry is inserted directly under its own marker, markers are never moved or removed (decision 0003). T27 sits after the T0 block like `feat/cosmyx-install-paths` (T17) and `ci/cosmyx-integrate` (T20), so their `CHANGELOG.md` blocks conflict textually: keep every block (integration order T0, T17, T20, T27). `SLOTS_BY_AREA["repo"]` and the decision 0003 `repo` line are one-line lists: union (`["T0", "T17", "T20", "T27"]` on `ci/cosmyx-integration`).
- `COSMYX.md` is only touched by this branch (and by `ci/cosmyx-integration` through its merge). Feature branches do not add their line to it, so it can lag: bundle 8 has no line for `feat/cosmyx-cloud-in-development` (PR #134, bundle 8, "feature in development" cloud login message, decision 0229, commits from 2026-11-30, after this branch's last commit of 2026-11-25).
- The "Decision: 0226" reference resolves only where `ci/cosmyx-integrate` is merged.

## Shared files with other branches

- `CHANGELOG.md` (T27, repo area, after T0, next to T17 and T20), `scripts/cosmyx/tests/test_foundation.py` and `wiki/decisions/0003-changelog-slots.md` (`repo` union).
- `cosmyx-src/changelog/`: this branch only.
