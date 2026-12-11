# 0258. The CI builds the Cosmyx translations once, on Linux, in the plan job, and every build leg copies them

## Status

Accepted. Supersedes the translation parts of decisions 0252 and 0256: the
`prepare` action no longer installs or drops languages and no longer grafts
translations; it copies the catalogues the plan job built. Corrected: the
build legs still need gettext's `msgfmt`, as before this decision, because
Orca's own `run_gettext` compiles the copied `.po` files into `.mo` files;
only `msgcat`, `msgmerge` and `msgattrib` are confined to the plan job. The
legs therefore compile the same `.po` files, not ship the same bytes; the
Consequences say so.

## Context

The Cosmyx translations are per-language JSON Lines files,
`cosmyx-src/trad/<lang>.jsonl`, one entry per line, merged by union across
feature branches. The base's feature-owned `scripts/cosmyx/trad.py` turns them
into Orca catalogues: `trad.py check` validates the files with Python alone,
`trad.py build --out DIR` writes `DIR/<lang>/OrcaSlicer_<lang>.po` (the Cosmyx
entries merged over Orca's catalogue with `msgcat --use-first`, checked with
`msgfmt -c`) and `DIR/trad.json`, `{"languages": [...]}`. Orca's own
`run_gettext` compiles every `localization/i18n/<lang>/OrcaSlicer_<lang>.po`
during the build, so writing the .po files before the build is enough.

The build needs gettext for `msgcat` and `msgfmt`. Installing it on each
runner means one install path per OS (apt, Homebrew, a Windows download with
its own version and licence checks), and three gettext versions could write
three different catalogues for the same commit. The legacy steps it replaces
(languages install and drop, the translation graft) are gone with the graft.

## Decision

- The plan job of `build.yml` (Ubuntu, once per run, before every deps and
  app job) installs gettext with apt and runs `build-plan trad --mode <mode>
  --out "$RUNNER_TEMP/cosmyx-trad"`, which calls `prepare.py --trad-out DIR`.
  That runs `trad.py check`, then `trad.py build --out DIR`, and reads back
  `DIR/trad.json`. The plan job uploads DIR as the artifact `cosmyx-trad`,
  kept as long as the run's packages (the plan's `retention_days`: 7 days in
  dev, the repository default in release), so re-running a failed leg days
  later still finds it. It runs after the release publisher gate and before
  the release plan, so a bad translation fails the run before any tag is pushed.
- `trad.py` absent: a dev build writes an empty `trad.json` with a notice; a
  release fails and names it (the rule of decision 0256 for feature scripts).
  A failing check or build, or a build without `trad.json`, fails the job.
- Every build leg of `build-app.yml` (not the universal macOS combine)
  downloads `cosmyx-trad` before `prepare`, and passes its folder as the
  action's `trad-dir` input. `prepare.py --trad-dir DIR` copies, after the
  restore of the committed tree and the fast tests and before the branding,
  the `.po` files of every language listed in `trad.json` into
  `localization/i18n/<lang>/`, creating the folder of a language Orca lacks.
  A language Cosmyx lacks keeps Orca's catalogue. Each listed name must be a
  language folder code (`^[a-z]{2,3}(_[A-Z]{2})?$`), so no name reaches
  outside the language folders; a missing or malformed `trad.json`, or a
  listed language without a .po file, fails the step.
- `worktree_clean.py hide` covers the copied catalogues as it covers the
  branding, so the build is not "-dirty". On a reused workspace the restore
  runs first, then the copy; a new language folder is untracked, and the next
  checkout's clean removes it.
- The prepare tests no longer include the graft or languages tests:
  `TEST_PATTERNS` is `test_worktree_clean.py` and `test_branding_*.py`. The
  translation tests need gettext and run in the tests job, where
  `COSMYX_REQUIRE_GETTEXT=1` on Linux turns a missing gettext into a failure.

## Consequences

- One gettext writes the catalogues of a run: the three OS compile the same
  `.po` files, each leg with its own `msgfmt`. The build legs keep the
  `msgfmt` that Orca's `run_gettext` needs.
- The legs depend on the plan job's artifact; they already needed the plan
  job and build the same commit.
- A local build writes the catalogues itself with the base's `trad-build`
  recipe and a local gettext.
- Removing it takes the gettext and translation steps and the upload of the
  plan job, the `trad` subcommand of `build_plan.py`, the download step of
  `build-app.yml`, the `trad-dir` input of the prepare action, `--trad-out`
  and `--trad-dir` of `prepare.py`, their tests, and this decision.
