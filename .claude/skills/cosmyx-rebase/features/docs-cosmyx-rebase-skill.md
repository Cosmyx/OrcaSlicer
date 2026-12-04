# docs/cosmyx-rebase-skill (PR #111)

## Purpose

The agent skill that rebuilds CosmoSlice on a new upstream OrcaSlicer release: `SKILL.md` (procedure and hard rules),
`branches.md` (every branch, parent, bundle, merge order, implicit dependencies, shared-file rules), `conflits.md`
(every conflict and break met, and what is expected on the current target) and one sheet per branch under
`features/`. It holds no code and no build logic: the mechanical work is done by the recipes of `ci/cosmyx-integrate`
(`just cosmo-rebase-check`, `just cosmo-integrate`), which this skill tells the agent to run first.

## Parent and dependencies

- Parent: `DEV` in `branches.json` (`integration_only: true`): the branch sits on the foundation and is merged last in
  the DEV integration, but `just cosmo-rebase-check` leaves it out of the replay (it only documents). Bundle 8.
- Reads, never edits: `scripts/cosmyx/integrate/branches.json` on `ci/cosmyx-integrate` (the machine list the table
  of `branches.md` mirrors), every branch's commits, the decision register.
- The `.claude/` folder is listed in a machine-wide git ignore on the maintainers' machines: add new files with
  `git add -f`.

Own commits: `git log --no-merges origin/docs/cosmyx-rebase-skill --not origin/DEV origin/chore/cosmyx-foundation`
(`2e3f552bf8` skill, `d01a5769ca` v2.5.1 dry run, `41a458c75a` v2.5.2 dry run, `36ea68ab35`, `b7c2d85737` run the
recipes first, `fd430b85f5`, `29ffc0702e`, `3fc774e3b2`, `edef7b2bfb`, `d3f721496c`, and the commit that brought the
skill to the dest/src branding engine and added the bundle-8 sheets).

## Changes

| File | Kind | What the change does |
|---|---|---|
| `.claude/skills/cosmyx-rebase/SKILL.md` | docs (Cosmyx-owned) | Procedure: find the tag, run the recipes, rebase, check, build through the draft PR, report; hard rules. |
| `.claude/skills/cosmyx-rebase/branches.md` | docs | Branch table in `branches.json` order with bundle and parents; implicit dependencies; shared-file rules; state at the last pass. |
| `.claude/skills/cosmyx-rebase/conflits.md` | docs | Expected trouble on the target tag, then the log (newest first). |
| `.claude/skills/cosmyx-rebase/features/*.md` | docs | One sheet per branch of `branches.json`. |

No upstream file, no `CLAUDE.md` or `AGENTS.md` is touched (the skill forbids it).

## Rebase risk zones

- None in code. Merges conflict only with itself (two passes editing the same sheet): keep the newest facts.
- The table of `branches.md` drifts from `branches.json` whenever a row is added on `ci/cosmyx-integrate`: compare
  both (order, parents, bundle) before a pass.

## Intent to preserve

- The skill describes what exists on `origin` at the time of the pass, with shas and decision numbers, so that an agent
  with no other context can rebuild an integration from zero.
- The recipes do the mechanical work; the skill only covers what they cannot decide (unknown conflicts, adaptations,
  builds, report).
- Branding: no row status, no validation command, no strict/tolerant mode (decision 0238); the skill never tells an
  agent to add, change or drop a `src` or a text row to make a check pass.

## Verification

- Every branch of `branches.json` has a row in `branches.md` (same order, parents, bundle) and a sheet in `features/`;
  every sheet link resolves.
- `python3 scripts/cosmyx/run_script_tests.py` on the branch (it carries the foundation tests only).
- No AI attribution and no secret value anywhere.

## Known pitfalls

- `.claude/` is globally git-ignored on the maintainers' machines: a new sheet written without `git add -f` is silently
  left out of the commit.
- Sheets written from a branch's older base go stale when the branch is restacked (for example the machine hook moved
  from `feat/cosmyx-models` to the foundation in `876fced408`): re-read the branch's own commits, not the sheet's list.

## Shared files with other branches

- None: every file is Cosmyx-owned and only this branch writes it.
