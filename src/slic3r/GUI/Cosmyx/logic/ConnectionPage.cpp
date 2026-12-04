#include "ConnectionPage.hpp"

namespace Slic3r {
namespace GUI {
namespace Cosmyx {

const char* const ORCA_CONNECTION_PAGE   = "web/orca/missing_connection.html";
const char* const COSMYX_CONNECTION_PAGE = "cosmyx/web/missing_connection.html";

const char* connection_page(bool printer_is_cosmyx)
{
    return printer_is_cosmyx ? COSMYX_CONNECTION_PAGE : ORCA_CONNECTION_PAGE;
}

} // namespace Cosmyx
} // namespace GUI
} // namespace Slic3r
