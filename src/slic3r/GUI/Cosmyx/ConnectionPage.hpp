#pragma once

// Which page the Device tab shows when the selected printer has no print host:
// a Cosmyx machine gets the Cosmyx copy of Orca's "missing connection" page,
// which shows the Cosmyx setup GIF; every other printer keeps Orca's page.
//
// wxWidgets-free, so the Catch2 tests in cosmyx-src/connection-gif/tests build
// it without the GUI. The swap itself is CosmyxConnectionPage.hpp.

namespace Slic3r {
namespace GUI {
namespace Cosmyx {

// Orca's page, relative to the resources folder, exactly as
// Sidebar::update_all_preset_comboboxes() (Plater.cpp) builds it.
inline constexpr const char* ORCA_CONNECTION_PAGE = "web/orca/missing_connection.html";
// The Cosmyx copy, relative to the resources folder. resources/ is installed
// whole on every OS, so resources/cosmyx/ ships with it.
inline constexpr const char* COSMYX_CONNECTION_PAGE = "cosmyx/web/missing_connection.html";

// The page to show for a printer without a connection, relative to the
// resources folder.
inline constexpr const char* connection_page(bool printer_is_cosmyx)
{
    return printer_is_cosmyx ? COSMYX_CONNECTION_PAGE : ORCA_CONNECTION_PAGE;
}

} // namespace Cosmyx
} // namespace GUI
} // namespace Slic3r
