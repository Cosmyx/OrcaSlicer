# 0231. macOS jobs can run on a self-hosted runner chosen by one repository variable

## Status

Accepted.

## Context

GitHub-hosted `macos-15` arm64 runners are starved: jobs are cancelled with
"The job was not acquired by Runner of type hosted even after multiple
attempts", and a build needs a dozen retries (decision 0217 reruns them, it
cannot make a runner appear). A spare Apple Silicon Mac can run these jobs.

Constraints:

- The repository is public. A pull request from a fork must never run on a
  machine of ours, whatever the approval settings.
- The Mac is also a personal machine. The runner must not read its owner's
  data, gain administrator rights, change machine-wide settings (power
  management, pf, keychains of other accounts) or fill its disk.
- Upstream's `vars.SELF_HOSTED` switches every OS at once to upstream's own
  self-hosted fleet, with tools and paths we do not have; it cannot be reused.
- Edits to upstream workflows must stay one-line hooks (decision 0002).

## Decision

- One repository variable, `COSMYX_MACOS_RUNNER`, holds the runner label
  (`cosmyx-macos-arm64`). Empty or unset: every job keeps today's runner.
- Every macOS job of `build_all.yml` (`build_macos_arch`,
  `build_macos_universal`, `unit_tests_macos_arm64`) and of
  `cosmyx-dev-build.yml` (`build_macos_arch`, `macos_dmg`,
  `unit_tests_macos_arm64`) picks its runner with:

  `vars.COSMYX_MACOS_RUNNER && (github.event_name != 'pull_request' || github.event.pull_request.head.repo.full_name == github.repository) && vars.COSMYX_MACOS_RUNNER || <today's runner>`

  so a pull request from a fork (or one whose fork was deleted) always falls
  back to a GitHub-hosted runner. In `build_all.yml` this is a prefix of the
  existing upstream expression on the same line, marked `# Cosmyx`. Fork pull
  requests also need approval for every outside contributor (repository
  setting).
- Steps that assume a GitHub-hosted machine check `runner.environment`, which
  GitHub sets to `self-hosted` on our runner, instead of a second variable:
  - `brew install` in `build_orca.yml` ("Install tools mac") and
    `build_deps.yml` (macOS deps) is skipped: the formulae are installed once
    by the Mac's administrator in the shared `/opt/homebrew`, which the runner
    account can read but not write. A private Homebrew prefix for the runner
    was rejected: Homebrew only pours most bottles in `/opt/homebrew`, and
    `build_release_macos.sh` hides `/opt/homebrew` from CMake
    (`CMAKE_IGNORE_PREFIX_PATH`), which another prefix would escape.
  - The `cosmyx-sign-macos` action never runs `sudo pfctl`. Its keychain stays
    temporary (in `RUNNER_TEMP`, deleted in an `always()` step, the search
    list and default keychain restored), and an account without a default
    keychain no longer fails the prepare step.
- `scripts/cosmyx/mac_runner/job_cleanup.sh` is the runner's job-started and
  job-completed hook: it removes leftover `cosmyx-signing` keychains and
  search list entries, resets a default keychain that pointed to one, and
  detaches disk images left mounted under the runner's work folder, for jobs
  that were cancelled before their own cleanup. It also empties the job's
  repository workspace (`GITHUB_WORKSPACE`), because the workspace is reused
  between jobs: a job that checked out with `sparse-checkout` (the cache
  check, admission and wait-for-deps jobs) left an index that
  `actions/checkout` did not repopulate in the next job, so the files were
  missing while `git status` was clean. Hosted runners never see this, as
  each job gets a fresh VM. The hook only empties a folder that resolves,
  symlinks followed, strictly inside the work folder and outside the
  runner's own `_*` folders (`_tool`, `_actions`, `_temp`...).
- The runner is installed by hand, following `wiki/cosmyx/mac-runner.md`: a
  hidden standard account with no sudo, its own APFS volume with a quota
  (owners enabled, mode 700), the owner's world-readable volumes and home set
  to 700, the runner as a LaunchDaemon run as that account under
  `caffeinate -s`, and `HOMEBREW_NO_AUTO_UPDATE=1` in the runner's `.env`.
  No script automates it: the steps need administrator rights on a personal
  machine and are done once.
- The macOS x86_64 build cross-compiles on the arm64 runner, as it already
  does on the arm64 hosted image; Rosetta 2 is installed for the configure
  checks that run x86_64 test programs.
- `cosmyx-mac-retry.yml` (decision 0217) needs no change: it only reruns jobs
  carrying the hosted-runner annotation, which a self-hosted job never gets.
  The hosted-runner admission queue of `build_check_cache.yml` ("Wait for a
  macOS runner") only applies to `macos-*` labels, so it is skipped too.

### OS exception

The runner, its hook script and its guide are macOS-only by nature (a macOS
runner account, APFS, launchd, the macOS keychain). The hook sits behind the
runner's job-hook interface and is the only implementation; its tests run on
macOS and Linux with fake `security`, `mount` and `hdiutil` commands, and skip
on Windows with that reason: the hook never runs there, and Git Bash hands it
MSYS paths (`/c/Users/...`) that do not match the native paths the tests
compare. The workflow tests run on every OS.

## Consequences

- Switching is one variable: set it to send our macOS jobs to the Mac, clear
  it to go back to GitHub-hosted runners. Nothing else changes.
- While the Mac is off or offline, macOS jobs queue (up to GitHub's 24 hours)
  instead of being cancelled. Clear the variable to fall back.
- Steps still guarded by `!vars.SELF_HOSTED` keep their hosted behaviour on
  the Mac: builds use `-j 3`, and "Free disk space" runs `sudo` (which fails,
  the account having no sudo) only when the boot volume has under 15 GiB
  free. Keep that space free.
- The deps cache key includes the runner label, so the first build on the Mac
  rebuilds the deps once.
- Removing it: drop the `vars.COSMYX_MACOS_RUNNER && ... ||` prefixes, the
  two `runner.environment` guards, the action's `runner.environment`
  condition, the hook script and its tests, then uninstall the runner as the
  guide says.
