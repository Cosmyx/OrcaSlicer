# Decision register

Every decision taken for the Cosmyx fork is recorded here, one file per
decision, so that parallel branches never edit the same file.

## Files

- Name: `NNNN-short-slug.md`, with a four-digit number and a lowercase,
  hyphenated slug (no spaces, safe on every OS).
- A new decision takes the next free number, reserved first in the
  coordination register (the earliest line wins), so two branches never take
  the same one. The base decisions use 0001-0004 and 0257 onwards; the CI
  decisions start at 0243.
- There is no index file to update: `just decisions` lists the register.

## Content

Each file starts with a title line `# NNNN. Title`, then these sections:

- **Status**: accepted, superseded by NNNN, or reverted.
- **Context**: the problem and the constraints.
- **Decision**: what was chosen.
- **Consequences**: what it costs, and what removing it would take.

A decision is never rewritten once merged. A new decision supersedes it and the
old file only gets its status changed.
