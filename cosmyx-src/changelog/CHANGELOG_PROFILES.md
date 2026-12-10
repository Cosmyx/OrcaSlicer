# CosmoSlice profiles changelog

Changes to the Cosmyx printer profiles (`resources/profiles/`) that a reader
of the release notes should know about. Other changes go in `CHANGELOG.md`,
next to this file.

## Rules

The "Cosmyx release" workflow reads this file (`release_lib/notes.py`, see
`wiki/cosmyx-ci/release.md`) and puts every entry added since the previous
published release into the "Profiles changelog" of the release notes.
Everything under this `## Rules` heading is ignored by the release notes.

- Periods are releases, newest first: `## Unreleased` holds the entries of the
  next release, then one `## <version>` per published release (`2.5.2.8`,
  `v2.5.2.8` or `2.5.2-8`). Any other `## ` heading and everything under it is
  ignored.
- Inside a period, `### Area` headings (a vendor or a printer, for example)
  group the entries; they are optional.
- An entry is a `- ` line, plus continuation lines that start with two spaces.
  A blank line ends it. HTML comments and fenced code blocks are ignored.
- Each entry says what changed for someone printing with the profile, and
  ends with its pull request and the new profile version.
- Every change records its entry in its own branch, in the same pull request.
- Breaking changes, removals and migrations carry **Breaking:**, **Removed:**
  or **Migration:** and say what the reader has to do; the notes list them
  first.
- An entry counts as new when the same entry (area and text) was not in this
  file at the previous release: moving entries from `Unreleased` to their
  version period after a release is safe, rewriting one lists it again.

## Unreleased
