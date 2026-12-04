# Cosmyx build and release recipes (T36). Imported by the root justfile.
# See wiki/cosmyx/release.md.

# Dry run of a release from the checked-out branch: version, tag, branch and notes; checks the remote, writes nothing.
release-plan INTRO="":
    {{python}} scripts/cosmyx/release/cli.py plan --intro {{quote(INTRO)}}

# Run the branding check as a release build will (strict, release ref; fails on any branding finding), from the checked-out tree.
release-branding:
    {{python}} scripts/cosmyx/release/cli.py branding --branch release/dry-run

# Start "Cosmyx build" on a pushed branch: MODE=DEV builds it (Windows unsigned), MODE=RELEASE tags and builds a release.
cosmyx-build BRANCH MODE="DEV" INTRO="":
    gh workflow run cosmyx-build.yml --repo {{repo}} --ref {{BRANCH}} -f mode={{MODE}} -f intro={{quote(INTRO)}}

# Show the latest "Cosmyx build" runs.
cosmyx-build-status:
    gh run list --repo {{repo}} --workflow cosmyx-build.yml --limit 5
