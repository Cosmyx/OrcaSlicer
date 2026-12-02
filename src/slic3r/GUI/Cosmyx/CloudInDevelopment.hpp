#ifndef slic3r_GUI_Cosmyx_CloudInDevelopment_hpp_
#define slic3r_GUI_Cosmyx_CloudInDevelopment_hpp_

// "Feature in development" message shown in place of the cloud login
// (decision 0229). The switch itself lives in logic/CloudInDevelopment.hpp.

namespace Slic3r {
namespace GUI {
namespace Cosmyx {

// When the cloud login is in development, shows the message and returns true,
// so the caller skips the login. Otherwise shows nothing and returns false.
// With deferred set, the message is shown on the next event loop iteration
// (for callers running inside a WebView message handler); the return value is
// the same.
bool show_cloud_in_development(bool deferred = false);

} // namespace Cosmyx
} // namespace GUI
} // namespace Slic3r

#endif // slic3r_GUI_Cosmyx_CloudInDevelopment_hpp_
