# User-Agent changelog

Feature `user-agent`, pull request [#167](https://github.com/Cosmyx/OrcaSlicer/pull/167).

Each version lists what breaks, what is new and what is fixed. A breaking change always says what you have to do.
Each version names the CosmoSlice release it ships in.

How it is built: hand edits of Orca's files, each line marked `Cosmyx`: the four User-Agents of
`src/slic3r/GUI/Widgets/WebView.cpp`, the unused login agent of `src/slic3r/GUI/WebUserLoginDialog.cpp` (both take the
version from `CosmyxVersion::app_version()` of the `version` feature, one include each), and the slicer check of the
four bundled `globalapi.js` files, which look for the slicer's name in the User-Agent. The edit is in the source on
purpose, not in a build step: any upstream change to these lines then conflicts at the next merge, so a new User-Agent
from upstream is always reviewed. `test_user_agent.py` pins the edited lines and fails if `BBL-Slicer` or
`BBL-Language` comes back anywhere in `src/` or `resources/web/`.

To remove it: put `BBL-Slicer/v%s`, `BBL-Language/%s` and their arguments back in the four User-Agents and the login
dialog, with the two `language_code` variables, delete the two `CosmyxVersion.hpp` includes, put
`RegExp('BBL-Slicer','i')` back in the four `globalapi.js`, then delete this folder.

## 1.0.0 - 2026-12-22 {#v1-0-0}

For CosmoSlice 2.5.4-9.

### New {#v1-0-0-new}

- The embedded browser introduces itself as CosmoSlice instead of BBL-Slicer, so a page that shows the User-Agent no
  longer names Bambu Lab. It carries the CosmoSlice version
  (`... CosmoSlice/v2.5.4-9 (dark)`), no longer the language tag, which nothing read, and the bundled pages (home, setup
  guide, dialogs) still find the slicer.
