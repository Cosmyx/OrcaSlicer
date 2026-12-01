#ifndef slic3r_GUI_Cosmyx_logic_CloudInDevelopment_hpp_
#define slic3r_GUI_Cosmyx_logic_CloudInDevelopment_hpp_

// Cosmyx switch for the cloud login (decision 0229).
//
// Until the Cosmyx cloud ships, every cloud login entry point shows a
// "feature in development" message instead of the login dialog. All of them
// funnel into GUI_App::ShowUserLogin(), and the homepage Login buttons into
// GUI_App::handle_web_request(); one hook line in each asks this switch.
//
// Turning the login back on (the CosmoCloud release) takes setting
// cloud_login_available to true here, and nothing else: the hooks then fall
// through to the upstream code.
//
// wxWidgets-free, so cosmyx_tests checks it directly.

namespace Slic3r {
namespace GUI {
namespace Cosmyx {

// Whether the cloud login is offered to the user.
inline constexpr bool cloud_login_available = false;

// True when the cloud login must be replaced by the "in development" message.
constexpr bool cloud_login_in_development(bool login_available = cloud_login_available)
{
    return !login_available;
}

} // namespace Cosmyx
} // namespace GUI
} // namespace Slic3r

#endif // slic3r_GUI_Cosmyx_logic_CloudInDevelopment_hpp_
