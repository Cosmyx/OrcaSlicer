# Branding recipes (T11). Imported by the root justfile. Tables: cosmyx-src/branding/.

# Run the branding guards on the tree, writing nothing; lists skipped rows and new OrcaSlicer images (MODE: strict or tolerant).
brand-check MODE="":
    {{python}} scripts/cosmyx/branding/cli.py check {{ if MODE == "" { "" } else { "--mode " + quote(MODE) } }}

# Brand the local tree as the CI does; MODE=tolerant skips text rows an older upstream base lacks. Undo with brand-revert.
brand-apply MODE="":
    {{python}} scripts/cosmyx/branding/cli.py apply {{ if MODE == "" { "" } else { "--mode " + quote(MODE) } }}

# Print the branding mode this environment selects (strict unless the upstream base is not DEV).
brand-mode:
    {{python}} scripts/cosmyx/branding/cli.py mode

# Restore every file the last brand-apply wrote, byte for byte.
brand-revert:
    {{python}} scripts/cosmyx/branding/cli.py revert

# Add a manifest row for every new OrcaSlicer image and overlay file, then rewrite the review tables.
brand-sync:
    {{python}} scripts/cosmyx/branding/cli.py sync

# Regenerate the review tables under wiki/cosmyx/branding-assets (replaced or kept, per row).
brand-table:
    {{python}} scripts/cosmyx/branding/cli.py render

# Each branding sub-task keeps its recipes in its own file, loaded when present,
# so the sub-task branches never edit this file (decision 0120).
import? 'branding-logos.just'
import? 'branding-colours.just'
import? 'branding-candidates.just'
import? 'branding-product-name.just'
