"""The RELEASE mode of the "Cosmyx build" workflow (decision 0236).

- `plan`: the release version, tag and branch names, and the refusals (a
  development base, a tag or a release branch that already exists, a base
  that is not a branch).
- `notes`: the release notes, taken from the CHANGELOG entries added since the
  previous Cosmyx release.
- `cli`: the command line the workflow and the just recipes call.

Standard library only.
"""
