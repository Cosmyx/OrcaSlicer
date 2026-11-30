#ifndef slic3r_GUI_Cosmyx_ConnectionPage_hpp_
#define slic3r_GUI_Cosmyx_ConnectionPage_hpp_

// Which page the Device tab shows when the printer has no connection set up
// (decision 0228). A Cosmyx machine gets the Cosmyx copy of Orca's page, which
// shows the Cosmyx setup GIF; every other printer keeps Orca's page.
//
// wxWidgets-free: compiled into libslic3r_gui and into cosmyx_tests.

namespace Slic3r {
namespace GUI {
namespace Cosmyx {

// Orca's page, relative to the resources folder, exactly as Plater.cpp builds it.
extern const char* const ORCA_CONNECTION_PAGE;
// The Cosmyx copy, relative to the resources folder.
extern const char* const COSMYX_CONNECTION_PAGE;

// The page to show for a printer without a connection, relative to the
// resources folder.
const char* connection_page(bool printer_is_cosmyx);

} // namespace Cosmyx
} // namespace GUI
} // namespace Slic3r

#endif // slic3r_GUI_Cosmyx_ConnectionPage_hpp_
