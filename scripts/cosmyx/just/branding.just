# Branding recipes (T11). Imported by the root justfile. Tables: cosmyx-src/branding/.

# Run the branding guards on the tree, writing nothing; lists every finding (COSMYX_BRAND_REF=refs/heads/release/x checks as a release).
brand-check:
    {{python}} scripts/cosmyx/branding/cli.py check

# Brand the local tree as the CI does. Undo with brand-revert.
brand-apply:
    {{python}} scripts/cosmyx/branding/cli.py apply

# Restore every file the last brand-apply wrote, byte for byte.
brand-revert:
    {{python}} scripts/cosmyx/branding/cli.py revert

# Add a {"dest"} row for every new OrcaSlicer image, then rewrite the review tables.
brand-sync:
    {{python}} scripts/cosmyx/branding/cli.py sync

# Regenerate the review tables under wiki/cosmyx/branding-assets (dest, src or kept, usage).
brand-table:
    {{python}} scripts/cosmyx/branding/cli.py render

# Each branding sub-task keeps its recipes in its own file, loaded when present,
# so the sub-task branches never edit this file (decision 0120).
import? 'branding-logos.just'
import? 'branding-colours.just'
import? 'branding-candidates.just'
import? 'branding-product-name.just'
