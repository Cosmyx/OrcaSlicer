# ci/cosmyx-mac-runner (PR #135)

## Purpose

GitHub-hosted `macos-15` arm64 runners are starved (jobs cancelled with "The job was not acquired by Runner of type
hosted even after multiple attempts"; decision 0217 reruns them but cannot make a runner appear). This branch lets every
macOS job of "Build all" and "Cosmyx dev build" run on a self-hosted Apple Silicon Mac chosen by one repository variable,
`COSMYX_MACOS_RUNNER` (label `cosmyx-macos-arm64`). Empty or unset: every job keeps today's runner. A pull request from a
fork always stays on a GitHub-hosted runner (public repository). Decision 0231, changelog slot T35 (`### CI-release`),
bundle 8.

## Parent and dependencies

- Three parents in `scripts/cosmyx/integrate/branches.json`:
  `"parents": ["chore/cosmyx-foundation", "ci/cosmyx-dev-build", "ci/cosmyx-macos-signing"]`. It edits files that only
  exist on its parents: `.github/workflows/cosmyx-dev-build.yml` (dev-build) and
  `.github/actions/cosmyx-sign-macos/action.yml` (macos-signing); its workflow test reads both.
- On the branch, the parents come in as three merges: `0bfb4c423e` (foundation), `27a137e0e1` (dev-build, tip
  `1a03d4a90e`), `7d1e80fad2` (macos-signing, tip `f3c9519fd8`; conflicts resolved in `CHANGELOG.md`,
  `test_foundation.py`, decision 0003, slot union).
- Own commits (`git log --no-merges origin/ci/cosmyx-mac-runner --not origin/DEV origin/chore/cosmyx-foundation
  origin/ci/cosmyx-dev-build origin/ci/cosmyx-macos-signing`), oldest first:
  - `501fb780f7` workflow hooks, action guards, job hook script, both tests;
  - `1b2284db14` guide `wiki/cosmyx/mac-runner.md`, decision 0231, slot T35;
  - `1841033217` changelog PR link;
  - `6e79c8ef4a` hook tests skip on Windows (Git Bash passes MSYS paths);
  - `04eb50ebee` job hook empties the job workspace (sparse-checkout leftovers).
- Not its own: `f3c9519fd8` ("sign and notarize development builds too") is on `ci/cosmyx-macos-signing`;
  `1a03d4a90e` ("sign and notarize the dev build's macOS DMGs") and `d45d1467ea` ("seal and verify the repacked macOS
  app before its DMG") are on `ci/cosmyx-dev-build` (`git branch -r --contains` lists those parents, mac-runner and
  `ci/cosmyx-integration`). They come through the parent merges and are replayed with their own branches.
- How `just cosmo-integrate` replays this row (`origin/ci/cosmyx-integrate:scripts/cosmyx/integrate/cli.py`):
  `own_commits` takes `rev-list --reverse --no-merges <tip> --not <each parent tip>` (the five commits above);
  `replay_base` checks out the replayed tip of the first parent (foundation), then for each other parent in list order
  runs `git merge --no-ff --no-commit <replayed parent>`, auto-resolves known conflicts (slots), and commits
  `Merge replayed parent ci/cosmyx-dev-build`, then `Merge replayed parent ci/cosmyx-macos-signing`. An unknown conflict
  aborts the merge and stops the run ("the replayed parents of ... do not merge"). The five own commits are then
  cherry-picked on top. A parent that was not replayed gives `SKIPPED (parent ... not replayed)`. When rebasing by hand,
  build the same base: rebased foundation, merge rebased dev-build, merge rebased macos-signing, then pick the five.
- Untouched but related: `cosmyx-mac-retry.yml` (0217) only reruns jobs with the hosted-runner annotation, which a
  self-hosted job never gets; `build_check_cache.yml`'s "Wait for a macOS runner" admission only applies to
  `startsWith(inputs.os, 'macos-')`, so the `cosmyx-macos-arm64` label skips it.

## Changes

| File | Ownership | Exact hook line / anchor |
|---|---|---|
| `.github/workflows/build_all.yml` | upstream, 3 one-line hooks | In jobs `build_macos_arch` (`uses: ./.github/workflows/build_check_cache.yml`), `build_macos_universal` (`uses: ./.github/workflows/build_orca.yml`) and `unit_tests_macos_arm64` (`uses: ./.github/workflows/unit_tests.yml`), the line under `with:` that is upstream `os: ${{ vars.SELF_HOSTED && 'orca-macos-arm64' \|\| 'macos-15' }}` becomes `os: ${{ vars.COSMYX_MACOS_RUNNER && (github.event_name != 'pull_request' \|\| github.event.pull_request.head.repo.full_name == github.repository) && vars.COSMYX_MACOS_RUNNER \|\| vars.SELF_HOSTED && 'orca-macos-arm64' \|\| 'macos-15' }} # Cosmyx` (prefix on the same line, upstream tail kept). On `v2.5.2`: lines 160, 171, 215, all three anchors present. |
| `.github/workflows/build_deps.yml` | upstream, 1 line | Step "Build on Mac ${{ inputs.arch }}" (`if: runner.os == 'macOS'`): upstream `if [ -z "${{ vars.SELF_HOSTED }}" ]; then` just above `brew install automake texinfo libtool pkgconf yasm nasm` becomes `if [ -z "${{ vars.SELF_HOSTED }}" ] && [ "${{ runner.environment }}" != self-hosted ]; then # Cosmyx`. On `v2.5.2`: line 135, present. |
| `.github/workflows/build_orca.yml` | upstream, 1 line | Step "Install tools mac" (`if: runner.os == 'macOS' && !inputs.macos-combine-only`): upstream `if [ -z "${{ vars.SELF_HOSTED }}" ]; then` just above `brew install libtool` becomes the same guarded line ending `# Cosmyx`. On `v2.5.2`: line 167, present. |
| `.github/workflows/cosmyx-dev-build.yml` | Cosmyx-owned (from `ci/cosmyx-dev-build`) | Jobs `build_macos_arch` (`os:`), `macos_dmg` (`runs-on:`), `unit_tests_macos_arm64` (`os:`): `macos-15` becomes `${{ vars.COSMYX_MACOS_RUNNER && (<fork guard>) && vars.COSMYX_MACOS_RUNNER \|\| 'macos-15' }}` (no `# Cosmyx` marker); 3-line comment above `build_macos_arch`. |
| `.github/actions/cosmyx-sign-macos/action.yml` | Cosmyx-owned (from `ci/cosmyx-macos-signing`) | "Prepare the signing keychain": `{ security default-keychain -d user 2> /dev/null \|\| true; }` (account without a default keychain). "Force stapler onto TCP": `if:` gains `&& runner.environment != 'self-hosted'` (never `sudo pfctl` on the Mac). |
| `scripts/cosmyx/mac_runner/job_cleanup.sh` | Cosmyx-owned | Runner job-started / job-completed hook (`ACTIONS_RUNNER_HOOK_JOB_STARTED` / `_COMPLETED` in the runner `.env`): removes `cosmyx-signing*` keychains and dead search-list entries, resets a stale default keychain to login, detaches disk images mounted under the work folder, empties `GITHUB_WORKSPACE` only when it resolves strictly inside the work folder and outside `_*` folders. Always exits 0. |
| `scripts/cosmyx/tests/test_mac_runner_workflows.py` | test | `MacosJobsUseTheHook` (every macOS job of both workflows has the exact expression; no macOS label outside it), `HookExpression` (evaluates the expression: unset keeps `macos-15` / `orca-macos-arm64`, fork PR never gets the label), `SelfHostedSafeSteps` (brew guards, pf condition, temporary keychain). |
| `scripts/cosmyx/tests/test_mac_runner_hook.py` | test | `JobCleanupHook` with fake `security`, `mount`, `hdiutil`; skipped on Windows and without bash. |
| `wiki/cosmyx/mac-runner.md` | docs | Install guide: APFS volume with quota, hidden standard account without sudo, closing the administrator's data, pinned runner with SHA-256, registration, job hook, LaunchDaemon under `caffeinate -s`, the variable, switch on/off, uninstall, known limits. |
| `wiki/decisions/0231-self-hosted-macos-runner.md` | docs | Decision, with the macOS-only OS exception. |
| `scripts/cosmyx/tests/test_foundation.py`, `wiki/decisions/0003-changelog-slots.md` | foundation files | `T35` appended to `CI-release` (on this branch `["T9", "T10", "T11a", "T13", "T15", "T23", "T35"]`; T15 from macos-signing, T23 from dev-build). |
| `CHANGELOG.md` | data | Line under `<!-- cosmyx-slot: T35 -->`, after the T23 line. |

Upstream files touched (outside Cosmyx-owned folders): `build_all.yml`, `build_deps.yml`, `build_orca.yml` only, five
lines in all (`git diff 7d1e80fad2 origin/ci/cosmyx-mac-runner --stat`). `build_orca.yml` also carries the
macos-signing hooks from the parent; this branch's line is separate (step "Install tools mac").

## Rebase risk zones

- `build_all.yml` churns heavily upstream. The hook is a prefix of the upstream `os:` expression: if upstream changes the
  tail (another label, another variable), keep upstream's new tail after `vars.COSMYX_MACOS_RUNNER && ... ||` and update
  `BUILD_ALL_OS` in the test. If upstream adds, renames or removes a macOS job, update `MACOS_JOBS` and hook the new job;
  `test_no_macos_runner_outside_the_hook` catches an unhooked macOS label.
- `build_deps.yml` / `build_orca.yml`: the guard sits on the line right before the `brew install` command; the test reads
  the line preceding `brew install automake` / `brew install libtool`. If upstream moves or rewrites the brew block,
  re-place the guard on its condition line.
- `build_check_cache.yml` decides macOS behaviour with `startsWith(inputs.os, 'macos-')` (runs the cache lookup on Linux,
  admission queue, `/Users/runner/work/...` path). The self-hosted label does not start with `macos-`; same logic on
  `v2.5.2` (lines 33, 75, 89).
- Merge of the three parents: a slot conflict is a union; any other conflict means the parents diverged on a shared file
  (`build_orca.yml`, `cosmyx-dev-build.yml`) and must be resolved before the five commits are picked.

## Intent to preserve

- One variable switches every macOS job; unset means no behaviour change (hooks are no-ops).
- A fork pull request never reaches the self-hosted machine.
- Self-hosted detection uses `runner.environment`, not upstream's `vars.SELF_HOSTED` (upstream's fleet, all OSes).
- No sudo, no Homebrew writes, no machine-wide change on the Mac; keychains stay temporary.
- The hook never fails a job and never deletes outside the job workspace.

## Verification

- `just test-scripts` (`test_mac_runner_workflows.py` on every OS, `test_mac_runner_hook.py` on macOS and Linux, slot
  checks); `just decisions`.
- With `COSMYX_MACOS_RUNNER=cosmyx-macos-arm64` and the runner online: a "Cosmyx dev build" run with `build:macos-arm64`
  runs `build_macos_arch`, `macOS DMG arm64` and the macOS unit tests on the self-hosted runner. With the variable
  cleared, the same run uses `macos-15`.

## Known pitfalls

- `6e79c8ef4a`: the hook tests failed on the Windows script-test job (Git Bash MSYS paths vs native paths); they skip on
  Windows with that reason.
- `04eb50ebee`: the runner reuses its workspace; a sparse-checkout job left an index that the next `actions/checkout`
  did not repopulate (`build_release_macos.sh` missing, `git status` clean). The hook empties the workspace before and
  after each job. After a hook change the copy on the Mac must be reinstalled (guide).
- While the Mac is off, macOS jobs queue (up to 24 hours) instead of failing: clear the variable to fall back.
- Steps still guarded by `!vars.SELF_HOSTED` keep hosted behaviour (`-j 3`; "Free disk space" runs `sudo` when the boot
  volume has under 15 GiB free, which fails on the runner account).
- The deps cache key includes the runner label: the first build on the Mac rebuilds the deps.

## Shared files with other branches

- `.github/workflows/cosmyx-dev-build.yml` (owned by `ci/cosmyx-dev-build`), `.github/actions/cosmyx-sign-macos/action.yml`
  (owned by `ci/cosmyx-macos-signing`), `.github/workflows/build_orca.yml` (macos-signing hooks too).
- `CHANGELOG.md` (T35), `scripts/cosmyx/tests/test_foundation.py` (`SLOTS_BY_AREA["CI-release"]`), decision 0003.
