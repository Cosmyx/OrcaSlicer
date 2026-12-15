#pragma once

// Cosmyx policy for the first-run setup guide (WebGuideDialog).
//
// Cosmyx builds always run in stealth mode: AppConfig::get_stealth_mode()
// returns true through a one-line hook, so cloud login, profile sync and the
// online vendor profile update stay off whatever the stored setting says. The
// guide must therefore never offer to leave stealth mode, nor to install the
// Bambu network plugin:
//
// - stealth_mode is reported as on, so the guide state matches the forced
//   getter, and SaveProfile() stores it as on;
// - network_plugin_install and network_plugin_compability are reported as "1"
//   (installed and compatible). resources/web/guide/22/22.js then keeps the
//   Finish button and never shows the Next button that leads to the stealth
//   mode page (4orca/) and the network plugin page (5/).
//
// The two network plugin keys are only read by 22.js. They trigger no
// download or install: that only follows the "network_plugin_install" command
// sent with "yes" by page 5, which is never reached.
//
// Called by a single hook line in GuideFrame::SaveProfileData(). Removing the
// feature takes deleting this file, that hook and its include, the hook in
// AppConfig::get_stealth_mode() and cosmyx-src/stealth-mode/.
//
// Header-only and wxWidgets-free, so cosmyx-src/stealth-mode/tests checks it
// without the GUI library.

#include <nlohmann/json.hpp>

namespace Slic3r {
namespace GUI {
namespace Cosmyx {

// Rewrites the guide profile sent to the web pages, and the dialog's own
// stealth flag that SaveProfile() writes to the app config.
inline void apply_guide_policy(nlohmann::json& profile, bool& stealth)
{
    stealth                               = true;
    profile["stealth_mode"]               = true;
    profile["network_plugin_install"]     = "1";
    profile["network_plugin_compability"] = "1";
}

} // namespace Cosmyx
} // namespace GUI
} // namespace Slic3r
