# 0261. Integration and twin merges read attributes from the target tree (attr.tree)

## Status

Accepted.

## Context

Files that parallel branches append to (the Cosmyx changelogs, the translation
JSON Lines files) are merged by union: their `.gitattributes` sets
`merge=union`, so two branches that each add lines merge without conflict.

Git reads `.gitattributes` from the working tree and the index. A bare
repository has neither, so it reads no attributes at all, even with `HEAD`
on a branch that carries them (git 2.43 to 2.45.2 read `HEAD` there; 2.45.3
and 2.46 reverted that). The integration check (`integration.py`) and the
twin rebuild (`sync_lib/twins.py`) merge with `git merge-tree` in a bare
scratch repository, so every pair of appends to a union file conflicted
there, although the same merge is clean in a clone.

## Decision

- Every `git merge-tree` the CI runs in a scratch repository passes
  `-c attr.tree=<target>`: the integration check uses the side it merges onto
  (DEV, then the last clean cumulative state), the twin rebuild uses the tip
  it re-applies the adaptation on. The target's `.gitattributes` decides how
  its files merge, as it does when a person merges into that branch.
- `attr.tree` is chosen over `--attr-source` and `GIT_ATTR_SOURCE`: it is
  scoped to the one command like the option, and it is the form the git
  documentation gives for bare repositories.
- The pull request rebase of the sync (`sync_lib/branches.py`) is unchanged:
  it runs in a scratch working tree with the target checked out, so git
  already reads the target's `.gitattributes` there (checked: two appends to
  a union file rebase cleanly, also when only the target has the attribute).
- Minimum git version: 2.46. `attr.tree` exists since git 2.43, and
  `git merge-tree` with an attribute source in a bare repository without an
  index crashed until 2.45.3 and 2.46. The Linux runners (`ubuntu-latest`) and
  the macOS hosts carry a newer git.

## Consequences

- The integration report lists two pull requests that only append to a union
  file as "merge directly", and a twin adaptation that appends to such a file
  re-applies cleanly.
- An older git ignores `attr.tree` without an error: the merges then report
  conflicts on union files instead of failing. The tests
  (`test_integration.MergeAttributesTest`,
  `test_sync_twins.RebuildTest.test_an_adaptation_appending_to_a_union_file_reapplies_cleanly`)
  fail on such a git.
- Removing this means dropping the `-c attr.tree=` argument from the two
  `merge-tree` calls and these tests, and accepting conflicts on every union
  file in the integration report and the twin rebuild.
