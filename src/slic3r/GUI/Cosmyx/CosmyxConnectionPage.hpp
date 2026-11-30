#ifndef slic3r_GUI_Cosmyx_CosmyxConnectionPage_hpp_
#define slic3r_GUI_Cosmyx_CosmyxConnectionPage_hpp_

// Cosmyx setup GIF on the Device tab (decision 0228). PrinterWebView::load_url()
// passes every URL it is asked to load through use_cosmyx_connection_page(),
// with one hook line; the choice itself is logic/ConnectionPage.hpp.

#include <wx/string.h>

namespace Slic3r {
namespace GUI {
namespace Cosmyx {

// Replaces url with the Cosmyx connection page when url is Orca's "missing
// connection" page and the selected printer is a Cosmyx machine. Any other
// URL, a printer's own web UI included, is left as it is.
void use_cosmyx_connection_page(wxString& url);

} // namespace Cosmyx
} // namespace GUI
} // namespace Slic3r

#endif // slic3r_GUI_Cosmyx_CosmyxConnectionPage_hpp_
