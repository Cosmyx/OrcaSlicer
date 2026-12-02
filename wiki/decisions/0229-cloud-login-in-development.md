# 0229. Cloud login shows a "feature in development" message

## Status

Accepted.

## Context

The Cosmyx cloud (CosmoCloud) is not ready for users yet, but the application
still offers a cloud login: the homepage Login buttons, and every feature that
needs a signed-in user (cloud pane handoff, plugin hub button of the texture
displacement gizmo, project download, `check_login()`). Users who press Login
should be told the feature is coming, not see an Orca or Bambu login page.

All these paths end in `GUI_App::ShowUserLogin(true, provider)`, which builds
and shows the `ZUserLogin` dialog: `request_login()`, `check_login()` and
`request_cloud_web_session()` call it, and `new ZUserLogin(` appears nowhere
else in `GUI_App.cpp`.

The homepage Login buttons send `homepage_login_or_register`,
`homepage_orca_login_or_register` or `homepage_bambu_login_or_register` to
`GUI_App::handle_web_request()`. With stealth mode forced on (decision 0070),
those commands are caught first by the stealth check, which shows "You are
currently in Stealth Mode" with a Quit Stealth Mode button (left visible,
decision 0071). That dialog would be the wrong message here.

## Decision

- The switch is `Cosmyx::cloud_login_available`, a `constexpr bool` set to
  `false` in `src/slic3r/GUI/Cosmyx/logic/CloudInDevelopment.hpp`
  (wxWidgets-free, unit tested by `cosmyx_tests`).
- `Cosmyx::show_cloud_in_development(bool deferred = false)`, in
  `src/slic3r/GUI/Cosmyx/CloudInDevelopment.cpp`, shows an Orca
  `MessageDialog` (themed, so dark mode works) titled "Cosmyx Cloud" with
  "This feature is in development. It will be available in a future
  version." and returns true while the login is not available; otherwise it
  shows nothing and returns false. With `deferred`, the dialog is posted with
  `CallAfter`, as the stealth dialog is, because the caller runs inside a
  WebView message handler.
- Two hook lines in `src/slic3r/GUI/GUI_App.cpp`, plus one include after
  `#include "WebUserLoginDialog.hpp"` (the line after
  `OrcaCloudServiceAgent.hpp` is taken by feat/cosmyx-cloud-server):
  - first statement of the `if (show) {` branch of `ShowUserLogin()`:
    `if (Cosmyx::show_cloud_in_development()) return;`. It covers every login
    path at once.
  - right before the stealth login check in `handle_web_request()`:
    `if (stealth_blocked_login_commands.count(command_str) && Cosmyx::show_cloud_in_development(true)) return "";`.
    It reuses the upstream set of the three homepage login commands, so only
    they are caught; the login info commands keep their stealth handling.
- "Cosmyx Cloud" is a product name: translators keep it in English.
- `scripts/cosmyx/tests/test_cloud_in_development.py` pins the hook lines,
  their place, the set of commands caught and the switch value.

## Consequences

- No cloud login dialog opens in Cosmyx builds; callers that test the login
  afterwards (`check_login()` returns false) behave as for a user who closed
  the dialog without signing in.
- Turning the login back on (feat/cosmyx-cloud-server, #109, once CosmoCloud
  ships) takes setting `cloud_login_available` to `true` and updating the
  switch checks in `tests/cosmyx/test_cosmyx_cloud_in_development.cpp` and
  `scripts/cosmyx/tests/test_cloud_in_development.py`. The hooks then fall
  through to the upstream code; no upstream file changes.
- Removing it: delete the two `CloudInDevelopment` files and the logic
  header, the include and the two hook lines in `GUI_App.cpp`, the two tests,
  and `localization/cosmyx/cloud-in-development/`.
