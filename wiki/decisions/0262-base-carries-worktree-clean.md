# 0262. The base carries worktree_clean.py so build-time edits never make a build -dirty

## Status

Accepted.

## Context

Before it builds, the CI edits tracked files in place: the translations are
written into `localization/i18n/<lang>/OrcaSlicer_<lang>.po` (decision 0257),
and the branding overlay rewrites images. OrcaSlicer marks a build "-dirty"
when `git diff --quiet HEAD` fails (`src/slic3r/GitCommitHash.cmake`), which
it runs whenever `git_commit_hash` is empty, and the CI leaves it empty for
every build that is not a pull request build. Without help, every dispatched
Cosmyx build would carry the "-dirty" suffix.

`scripts/cosmyx/worktree_clean.py` already solves this: `hide` sets git's
skip-worktree bit on every edited tracked file and checks that the tree reads
clean; the CI prepare step runs it last, after every edit. Until now it only
lived on the feature branches (14 of them, byte-identical), so a branch
without it built "-dirty" as soon as anything edited a tracked file.

## Decision

- The base carries `scripts/cosmyx/worktree_clean.py` and its two tests,
  `test_worktree_clean.py` and `test_breaker_i18n_worktree_clean.py`, under
  their existing names.
- `worktree_clean.py` and `test_breaker_i18n_worktree_clean.py` are
  byte-identical to the feature branches' copies (blobs `25ca0f9609` and
  `064d100945`), so rebasing those branches is a clean identical add.
- `test_worktree_clean.py` is the feature branches' copy (blob `81d1b876e4`)
  without its `PrepareActionTests` class. That class reads
  `.github/actions/cosmyx-prepare/action.yml`, which the CI renamed to
  `.github/actions/prepare/action.yml`; on the base it fails with a missing
  file, and the CI prepare step runs this test file before every build. The
  prepare action belongs to the CI, so its checks belong in the CI's own tests,
  not here. Feature branches that carry the old copy resolve the add/add
  conflict by taking the base's file.

## Consequences

- Every build of the base and of any branch on it reads clean after `hide`,
  whatever edits the build made.
- The trust-before-git check of the prepare action is no longer tested from
  the base; the CI side has to cover it in its own tests.
- Removing this takes deleting the script and its two tests; the CI prepare
  step then skips `hide` in dev, fails in release (decision 0256), and dev
  builds that edit tracked files become "-dirty" again.
