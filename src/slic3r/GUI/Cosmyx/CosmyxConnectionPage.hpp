#pragma once

// Cosmyx setup GIF on the Device tab. When the printer has no print host,
// Sidebar::update_all_preset_comboboxes() (Plater.cpp) builds the file URL of
// Orca's "missing connection" page and the main frame hands it to
// PrinterWebView::load_url(). That function is the only way a URL reaches the
// view: the lazy first build, the load while the tab is hidden and every
// printer change go through it, and every printer change (the first load at
// startup included) rebuilds the URL, so no subscription to the Cosmyx
// machine flag is needed. Selecting the tab reloads the current page to replay
// the GIF, whichever page it is.
//
// One hook line, the first statement of load_url(), passes the URL through
// use_cosmyx_connection_page(). It hooks there rather than at the URL build in
// Plater.cpp because that build is a brace-less if/else that other Cosmyx
// branches also touch, while PrinterWebView.cpp is touched by no other one.
// Orca's page and GIF stay untouched, and any other printer gets the very URL
// upstream built. The page strings come from add_page_strings() in
// PrinterWebView.cpp, keyed by data-i18n ids the Cosmyx copy shares.
//
// If upstream renames or moves its page, the swap silently stops and Orca's
// page shows: cosmyx-src/connection-gif/test_connection_page.py pins the path
// against Plater.cpp, the hook lines and the shared keys and files.
//
// Header-only, so no upstream source list is edited. Removing it takes
// deleting the two lines marked Cosmyx in PrinterWebView.cpp and the one in
// tests/CMakeLists.txt, this file, ConnectionPage.hpp, resources/cosmyx/web/
// and cosmyx-src/connection-gif/.

#include <boost/filesystem/path.hpp>

#include <wx/string.h>

#include "libslic3r/Utils.hpp"
#include "slic3r/GUI/Cosmyx/ConnectionPage.hpp"
#include "slic3r/GUI/Cosmyx/CosmyxMachineHook.hpp"
#include "slic3r/GUI/GUI.hpp"

namespace Slic3r {
namespace GUI {
namespace Cosmyx {

// The file URL of a page under the resources folder, built the way Plater.cpp
// builds Orca's page URL, so the comparison below holds on every OS.
inline wxString connection_page_url(const char* page)
{
    return file_url_from_path(boost::filesystem::path(resources_dir()) / page);
}

// Replaces url with the Cosmyx connection page when url is Orca's "missing
// connection" page and the selected printer is a Cosmyx machine. Any other
// URL, a printer's own web UI included, is left as it is.
inline void use_cosmyx_connection_page(wxString& url)
{
    if (url == connection_page_url(connection_page(false)))
        url = connection_page_url(connection_page(current_printer_is_cosmyx()));
}

} // namespace Cosmyx
} // namespace GUI
} // namespace Slic3r
