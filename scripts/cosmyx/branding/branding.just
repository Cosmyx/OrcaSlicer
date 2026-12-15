# Branding recipes, imported by the root justfile. Tables: cosmyx-src/branding/.
# The build applies the branding through scripts/cosmyx/apply_branding.py, a
# step of cosmyx_steps.py (decision 0268); these recipes run the same engine
# by hand.

# Run the branding guards on the tree, writing nothing; lists every finding (COSMYX_BRAND_REF=refs/heads/release/x checks as a release).
brand-check:
    {{python}} scripts/cosmyx/branding/cli.py check

# Brand the local tree as the build step does. Undo with brand-revert.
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

# Render the derived logos (ICO, ICNS, MSIX and other PNGs) from the vendored SVG master in the pinned resvg image (needs Docker).
brand-derive:
    {{python}} scripts/cosmyx/branding/derive/derive.py write --docker

# Fail when a committed derived logo differs from a fresh render in the pinned resvg image (needs Docker).
brand-derive-check:
    {{python}} scripts/cosmyx/branding/derive/derive.py check --docker

# Render every derived logo twice in the pinned resvg image and fail if the two runs differ (needs Docker).
brand-derive-stable:
    {{python}} scripts/cosmyx/branding/derive/derive.py stable --docker
