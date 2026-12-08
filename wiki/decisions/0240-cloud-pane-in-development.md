# 0240. The cloud pane and the login side panel follow the cloud login switch

## Status

Accepted.

## Context

Decision 0229 replaced every cloud login dialog with a "feature in
development" message. OrcaSlicer 2.5.2 added another way in: the home page
Cloud entry (renamed "Cosmyx Cloud" by the branding) opens an embedded pane on
`https://cloud.orcaslicer.com`, which carries its own sign-in form. It never
calls `ShowUserLogin()`, so the 0229 hooks do not see it. A user could sign in
to the OrcaSlicer cloud from CosmoSlice, and the session was then stored in the
system keychain.

The home page also shows a login side panel (the cloud account rows), which
only makes sense once the cloud is available.

## Decision

- `Cosmyx::block_cloud_pane()`, next to `show_cloud_in_development()` in
  `src/slic3r/GUI/Cosmyx/CloudInDevelopment.cpp`, returns false when the login
  is available. Otherwise it posts, with `CallAfter`: `GotoMenu('recent')` on
  the home page (the page has already switched itself to cloud mode before it
  asks for the pane, so this takes it back to the Recent board and clears the
  highlight), then the in-development message. It returns true.
- One hook line opens `GUI_App::open_orca_cloud()`:
  `if (Cosmyx::block_cloud_pane()) return;`. Every way into the pane goes
  through that function, so the pane is never created.
- `AppConfig::get_hide_login_side_panel()` returns true, as
  `get_stealth_mode()` does for decision 0070. The "Hide login side panel"
  preference keeps its stored value but has no effect.
- `scripts/cosmyx/tests/test_cloud_in_development.py` pins both hook lines;
  `tests/cosmyx/test_cosmyx_cloud_in_development.cpp` checks the forced
  getter.

## Consequences

- No OrcaCloud page loads in Cosmyx builds, and the home page has no login
  panel.
- The preference checkbox can show "off" while the panel stays hidden, the
  same trade-off as the forced stealth mode.
- Turning the cloud on (CosmoCloud) takes the 0229 switch, which also opens
  the pane, and removing the `AppConfig.cpp` hook line if the side panel
  should follow the preference again.
- Removing it: delete `block_cloud_pane()`, its two hook lines and their
  tests.
