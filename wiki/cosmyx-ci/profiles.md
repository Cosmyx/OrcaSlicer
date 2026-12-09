# Cosmyx profiles in the CI

The Cosmyx printer, process and filament profiles (`resources/profiles/Cosmyx.json`
and `resources/profiles/Cosmyx/`) are checked before anything is built, and
their version is stamped on every build. The script is
`scripts/cosmyx/ci/profiles.py`; decisions 0249 (checks) and 0250 (stamp).

A branch without `resources/profiles/Cosmyx.json` (DEV before the profiles
land) skips every command with a notice and exits 0.

## Version form

OrcaSlicer reinstalls a vendor's system profiles on a user's machine only when
the bundled `Cosmyx.json` `version` is greater than the installed one. It reads
`AA.BB.CC.DD` as major `AA`, minor `BB` and patch `CC*100 + DD`
(`deps_src/semver/semver.c`). The CI accepts exactly two ASCII digits per part:
other forms parse, but compare wrongly (`02.01.00.123` reads as newer than
`02.01.01.00`).

## Checks (`tests` job)

```sh
just -f scripts/cosmyx/ci/justfile profiles-check [--latest-version V|none] [--run-number N]
```

1. Version: the file's version has the form above, and the version this run
   will stamp (from `--run-number`, or `$GITHUB_RUN_NUMBER`) is greater than
   the latest recorded version (below). Without a run number, `AA.BB.99.99`
   must be greater, so some build of this `AA.BB` can still be newer.
2. Inheritance: every `inherits` of a preset listed in `Cosmyx.json`
   (`machine_list`, `process_list`, `filament_list`) resolves to a preset of
   the same type that OrcaSlicer loads: present in a file and listed in the
   index. A filament may also inherit an `OrcaFilamentLibrary` filament, which
   OrcaSlicer loads before every vendor. The chain goes up to a root preset
   with no `inherits`, without a cycle. A preset's name is the `name` of its
   file, as OrcaSlicer reads it. An index entry without a `name` is an error:
   OrcaSlicer drops it silently (`get_name_and_subpath` keeps an entry only
   with both a `name` and a `sub_path`), so its preset is never loaded and a
   child inheriting it is reported with a missing parent.
3. Listing order and names: OrcaSlicer installs each list of the index in
   order and finds a parent only among the presets installed before its child
   (`PresetBundle::install_vendor_entries`), so a parent listed after its child
   is an error. A name listed twice in one list is an error too: OrcaSlicer
   keeps only the first, and every listed file is still checked.

Each error names the file, the broken link and the chain that reaches it, for
example:

```text
resources/profiles/Cosmyx/filament/standard/X.json: inherits 'Cosmyx PLA base', which is in
resources/profiles/Cosmyx/filament/base.json but not listed in resources/profiles/Cosmyx.json,
so OrcaSlicer never loads it: add it to the index; chain: X -> Cosmyx PLA base
```

Locally, without a GitHub token: `profiles-check --latest-version none`.

## Version stamp (`plan` and `app-<os>` jobs)

The file keeps `AA.BB`, set by hand for big changes. Every build writes `CC.DD`
from the run number of `build.yml`: `CC = n // 100`, `DD = n % 100`, so every
build is newer than every earlier one, dev and release alike, up to 9999 builds
per `AA.BB`. A re-run of the same run keeps the same number.

- `plan` computes the version once:
  `python3 scripts/cosmyx/ci/profiles.py compute --run-number N` prints it
  alone on stdout. It fails when `N` is outside 1..9999 or when the result is
  not greater than the latest recorded version.
- Every `app-<os>` job writes that same value before its preset cache is
  generated: `just -f scripts/cosmyx/ci/justfile profiles-stamp --version V`.
  It rewrites only the `version` value (tabs, key order, line endings and a BOM
  are kept) and refuses a version whose `AA.BB` differs from the file's. The
  stamp lives in the build workspace only and is never committed.
- The run summary carries `Cosmyx profile version: AA.BB.CC.DD`.

`build.yml` must never be renamed: its run number would restart at 1 and every
build would be older than the last release. The refusal above catches it; the
fix is to raise `BB` once.

## Latest recorded version

The latest published GitHub release (not a draft, not a pre-release) records
the profile version it shipped in a marker line of its body, written by
`release.py publish`. Only a line that is exactly the marker counts, with
nothing before it on the line; the last such line wins, and text added below
it when the draft is published (a footer, GitHub's "Full Changelog" line) is
ignored. The notes keep only bullets and drop HTML comment lines, so a marker
quoted in a `CHANGELOG.md` entry never forms such a line.

```text
<!-- cosmyx-profile-version: 02.01.00.42 -->
```

A published release without the marker line fails the check: the
`Cosmyx.json` committed at its tag holds the unstamped `AA.BB.00.00`, so
reading it would silently lower the bound. Add the line, with the version that
release shipped, to its body on GitHub, or pass `--latest-version` to check
without GitHub. No published release means no lower bound.
