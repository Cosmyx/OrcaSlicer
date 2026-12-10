# feat/cosmyx-cloud-in-development (PR #134)

Analysed commits: `git log --no-merges origin/feat/cosmyx-cloud-in-development --not origin/DEV origin/feat/cosmyx-stealth-mode` (5 commits: `022965488e`, `2dfcfbccff`, `205115ae2c`, `ffab4a5bfb`, `51f1023988`). Compared with `origin/DEV`, `origin/feat/cosmyx-cloud-server` and `v2.5.2` (`f92a7c065c`).

## Purpose

The Cosmyx cloud (CosmoCloud) is not ready for users, so every cloud login entry point shows one "feature in development" message (title "Cosmyx Cloud", text "This feature is in development. It will be available in a future version.") instead of the Orca or Bambu login dialog, or instead of the stealth mode "Quit Stealth Mode" dialog for the homepage Login buttons (`022965488e`, decision 0229). The switch is a `constexpr bool` (`Cosmyx::cloud_login_available = false`); the CosmoCloud release turns the login back on by setting it to `true`, with no upstream file change. Bundle 8 (`branches.json` row `bundle: 8`). Changelog slot T34 (GUI).

## Parent and dependencies

- Parent: `feat/cosmyx-stealth-mode` (bundle 8), single parent in `scripts/cosmyx/integrate/branches.json`. The homepage hook sits right before the upstream stealth login check and reuses the upstream set `stealth_blocked_login_commands`; the parent adds no line to `GUI_App.cpp` (its `GUI_App.cpp` equals `origin/DEV`'s).
- Child: `feat/cosmyx-languages` (PR #123, bundle 9) has three parents in `branches.json`: `feat/cosmyx-translations-fill`, `feat/cosmyx-update-check`, `feat/cosmyx-cloud-in-development` (third). Its merge `a8f30db4ac` ("take feat/cosmyx-cloud-in-development, whose catalogues this branch now translates") takes this branch; it then adds the nine catalogues of the languages that do not exist on this base (`da_DK`, `el_GR`, `en_GB`, `fi_FI`, `ga_IE`, `nb_NO`, `nl_BE`, `pt_PT`, `zh_HK`) under `localization/cosmyx/cloud-in-development/` (`51f1023988` removed them here; "languages-sync-features adds them back").
- Catalogues: the branch carries no i18n tool. Its catalogues follow the per-feature layout `localization/cosmyx/<feature>/messages.pot` + `<lang>.po` of `feat/cosmyx-translations` (PR #95), whose extractor and build-time graft consume them; `51f1023988` regenerated them in the extractor's canonical form. `CloudInDevelopment.cpp` is not added to `localization/i18n/list.txt`.
- Upstream APIs it relies on: `GUI_App::ShowUserLogin(bool show, const std::string& provider)` and its `if (show) {` branch (the only `new ZUserLogin(` in `GUI_App.cpp`), `GUI_App::handle_web_request()` with `stealth_blocked_login_commands` (`homepage_login_or_register`, `homepage_orca_login_or_register`, `homepage_bambu_login_or_register`), `MessageDialog`, `wxGetApp().mainframe`, `wxGetApp().CallAfter`.

## Changes

| File | Ownership | Exact hook line / anchor |
|------|-----------|--------------------------|
| `src/slic3r/GUI/GUI_App.cpp` (include) | upstream hook | `#include "Cosmyx/CloudInDevelopment.hpp" // Cosmyx`, on the line right after `#include "WebUserLoginDialog.hpp"` (line 16 on v2.5.2 and DEV; followed upstream by `#include "WebViewDialog.hpp"`). Deliberately not after `#include "OrcaCloudServiceAgent.hpp"`: that line belongs to `feat/cosmyx-cloud-server`. |
| `src/slic3r/GUI/GUI_App.cpp` (login hook) | upstream hook | In `void GUI_App::ShowUserLogin(bool show, const std::string& provider)`, first statement inside `    if (show) {` (after the comment `// Show user Login Dialog for specified cloud`, before `        try {`): `        if (Cosmyx::show_cloud_in_development()) return; // Cosmyx: cloud login in development (decision 0229)`. |
| `src/slic3r/GUI/GUI_App.cpp` (homepage hook) | upstream hook | In `std::string GUI_App::handle_web_request(std::string cmd)`, right after the `stealth_blocked_info_commands` block (ending `return "";` / `}`) and directly BEFORE `            if (app_config->get_stealth_mode() && stealth_blocked_login_commands.count(command_str)) {`: `            if (stealth_blocked_login_commands.count(command_str) && Cosmyx::show_cloud_in_development(true)) return ""; // Cosmyx: cloud login in development (decision 0229)`. |
| `src/slic3r/GUI/Cosmyx/logic/CloudInDevelopment.hpp` | Cosmyx-owned | wxWidgets-free switch: `inline constexpr bool cloud_login_available = false;`, `constexpr bool cloud_login_in_development(bool login_available = cloud_login_available)`. |
| `src/slic3r/GUI/Cosmyx/CloudInDevelopment.hpp`, `.cpp` | Cosmyx-owned | `bool show_cloud_in_development(bool deferred = false)`: shows a themed `MessageDialog` (`wxOK | wxICON_INFORMATION | wxCENTRE`) and returns true while the login is off; `deferred` posts it with `CallAfter` (WebView handler). Strings `_L("Cosmyx Cloud")` and `_L("This feature is in development. ...")` with `// TRN` comments. |
| `localization/cosmyx/cloud-in-development/messages.pot` and 23 `<lang>.po` (`ca cs de en es eu fr hu it ja ko lt nl pl pt_BR ru sv th tr uk vi zh_CN zh_TW`) | Cosmyx-owned | 2 msgids. `fr` in `022965488e`; the others machine-translated with `# AI Translated` in `ffab4a5bfb` ("Cosmyx Cloud" kept in English everywhere); regenerated canonically and cut to the languages of this base in `51f1023988`. |
| `tests/cosmyx/test_cosmyx_cloud_in_development.cpp` | test (Catch2) | Switch value and `cloud_login_in_development()` truth table. |
| `scripts/cosmyx/tests/test_cloud_in_development.py` | test | Pins the include (line right after `WebUserLoginDialog.hpp`), the login hook (previous line exactly `    if (show) {`, within 5 lines of the `ShowUserLogin` signature, before the single `new ZUserLogin(`), the homepage hook (next line contains `stealth_blocked_login_commands.count(command_str)` and `get_stealth_mode()`), the exact three-command set, exactly 3 own `// Cosmyx` lines, and `cloud_login_available = false`. |
| `scripts/cosmyx/tests/test_foundation.py`, `wiki/decisions/0003-changelog-slots.md` | foundation data | `T34` appended to `SLOTS_BY_AREA["GUI"]` and to the `GUI` marker list. |
| `wiki/decisions/0229-cloud-login-in-development.md` | docs | Decision 0229. |
| `CHANGELOG.md` | data | `<!-- cosmyx-slot: T34 -->` block opened right after the `<!-- cosmyx-slot: T11f -->` marker (before `### i18n`), PR link added in `205115ae2c`. |

Files outside Cosmyx-owned folders (`git diff origin/feat/cosmyx-stealth-mode...origin/feat/cosmyx-cloud-in-development --stat`): only `src/slic3r/GUI/GUI_App.cpp` (3 added lines, no deletion).

## Rebase risk zones

| Upstream file / function | In v2.5.2 | DEV vs v2.5.2 | Churn |
|--------------------------|-----------|---------------|-------|
| `GUI_App.cpp`, include `#include "WebUserLoginDialog.hpp"` | present, line 16 | line 16 on DEV | `GUI_App.cpp`: 246 commits on DEV since 2026-01-01; 11 commits in `v2.5.2..origin/DEV`; `git diff v2.5.2 origin/DEV` 32+/21- |
| `GUI_App::ShowUserLogin`, `    if (show) {` | present, signature line 5128, `if (show) {` 5131; exactly one `new ZUserLogin(` | 5138 / 5141 on DEV | same file |
| `GUI_App::handle_web_request`, `stealth_blocked_login_commands` set and its stealth check | present: set line 5534 (same three commands), check line 5546 | 5544 / 5556 on DEV | same file |

All three anchors exist on `v2.5.2`. The branch's `GUI_App.cpp` diff applies to `v2.5.2:src/slic3r/GUI/GUI_App.cpp` with `git apply --check` (hunks 2 and 3 at offset -10, no fuzz).

## Intent to preserve

- One switch, `Cosmyx::cloud_login_available`, in a wxWidgets-free header; flipping it to `true` must be the only change needed to restore the login (the hooks then fall through to upstream code).
- The login hook covers every login path at once because every path ends in `ShowUserLogin(true, ...)`: keep it the first statement of the show branch, before the `ZUserLogin` dialog is built. If upstream adds a second place that builds `ZUserLogin` (or another login dialog), it needs the same guard, and the Python test fails on the count of `new ZUserLogin(`.
- The homepage hook catches exactly the upstream login command set, and runs before the stealth check so the stealth "Quit Stealth Mode" dialog is never shown for login; the login info commands keep their stealth handling. If upstream renames the set or the commands, follow its new name and keep the hook right before the stealth login check.
- The homepage path must stay deferred (`show_cloud_in_development(true)`): it runs inside a WebView message handler.
- "Cosmyx Cloud" stays in English in every catalogue.

## Verification

- Catch2: `ctest --test-dir build -C Release -R cosmyx --output-on-failure` (`test_cosmyx_cloud_in_development.cpp`).
- `just test-scripts` (`test_cloud_in_development.py`, slot lists in `test_foundation.py`); `just decisions`.
- Manual: Home tab Login button, and a feature needing a login (for example project download): a "Cosmyx Cloud" information dialog appears, no login page, no stealth dialog; `check_login()` callers behave as after a closed login dialog.

## Known pitfalls

- The test pins the include on the line right after `#include "WebUserLoginDialog.hpp"`; any other branch adding an include there breaks it. `feat/cosmyx-cloud-server` and `feat/cosmyx-plugin-signing` use the line after `OrcaCloudServiceAgent.hpp`, `feat/cosmyx-install-paths` hooks near line 26: do not move this include to either spot.
- `test_only_three_hook_lines` counts only lines carrying `// Cosmyx` and `CloudInDevelopment` or `show_cloud_in_development`; other branches' `// Cosmyx` lines do not count.
- `SLOTS_BY_AREA["GUI"]` is a one-line list: every branch adding a GUI slot conflicts there textually; keep the union (on `ci/cosmyx-integration`: `T5 ... T11f, T28, T33, T34, T25, T26, T16, T18, T24, T11g, T31`).
- The nine extra-language catalogues are absent on purpose on this branch; do not restore them here, they come with `feat/cosmyx-languages`.
- The bundle 8 section of `cosmyx-src/changelog/COSMYX.md` (`docs/cosmyx-changelogs`) has no line for this feature.

## Shared files with other branches

- `src/slic3r/GUI/GUI_App.cpp`: hooked by many branches, none on the same lines. Closest: `feat/cosmyx-cloud-server` and `feat/cosmyx-plugin-signing` (include after line 5, `on_init_network` around line 4171), `feat/cosmyx-install-paths` (include around line 26). `feat/cosmyx-languages` carries this branch's three lines through its merge `a8f30db4ac`.
- Relation to `feat/cosmyx-cloud-server` (PR #109, bundle 9, sibling on `feat/cosmyx-stealth-mode`): no shared C++ line. Cloud-server adds `#include "Cosmyx/logic/CloudServer.hpp" // Cosmyx` after `#include "OrcaCloudServiceAgent.hpp"` (line 5) and `Cosmyx::apply_cloud_server(*app_config);` in `on_init_network()`; this branch touches line 16, `ShowUserLogin()` and `handle_web_request()`. `GUI_App.cpp` merges cleanly. Textual conflicts only in the shared slot files: `CHANGELOG.md` (both open their block right after `<!-- cosmyx-slot: T11f -->`: T34 here, T18 there; keep both blocks, integration order puts T34 before T18), `test_foundation.py` `SLOTS_BY_AREA["GUI"]` and decision 0003 `GUI` line (union, T34 and T18). Behaviour when both are integrated: cloud-server points the agents at CosmoCloud and lets stealth mode be turned off, but every login still shows the "in development" message, because `cloud_login_available` stays `false` and the homepage hook runs regardless of stealth mode. Decision 0229 says the login is turned back on by feat/cosmyx-cloud-server once CosmoCloud ships, by setting the switch to `true` and updating the two switch tests; `origin/feat/cosmyx-cloud-server` does not do it yet (it does not contain `CloudInDevelopment.hpp`).
- `localization/cosmyx/cloud-in-development/`: also written by `feat/cosmyx-languages` (nine extra languages); same folder layout as `localization/cosmyx/cloud-server/` but separate folders, no overlap.
- `CHANGELOG.md` (T34), `test_foundation.py` and decision 0003 (`GUI` union), `wiki/decisions/0229` (also present on `feat/cosmyx-languages` and `ci/cosmyx-integration` through merges, same file).
