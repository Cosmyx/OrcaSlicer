#include "CosmyxConnectionPage.hpp"

#include <boost/filesystem/path.hpp>

#include "libslic3r/Utils.hpp"

#include "slic3r/GUI/GUI.hpp"

#include "CosmyxMachineHook.hpp"
#include "logic/ConnectionPage.hpp"

namespace Slic3r {
namespace GUI {
namespace Cosmyx {

namespace {

// Built the way Plater.cpp builds Orca's page URL, so the comparison below
// holds on every OS.
wxString page_url(const char* page)
{
    return file_url_from_path(boost::filesystem::path(resources_dir()) / page);
}

} // namespace

void use_cosmyx_connection_page(wxString& url)
{
    if (url == page_url(connection_page(false)))
        url = page_url(connection_page(current_printer_is_cosmyx()));
}

} // namespace Cosmyx
} // namespace GUI
} // namespace Slic3r
