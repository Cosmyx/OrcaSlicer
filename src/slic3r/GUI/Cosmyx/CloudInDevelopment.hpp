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

// When the cloud login is in development, keeps the embedded cloud pane closed:
// takes the homepage back to its Recent board (the page has already switched to
// cloud mode when it asks for the pane), shows the message and returns true.
// Otherwise does nothing and returns false. Always deferred, as the pane is
// opened from WebView message handlers.
bool block_cloud_pane();

} // namespace Cosmyx
} // namespace GUI
} // namespace Slic3r

#endif // slic3r_GUI_Cosmyx_CloudInDevelopment_hpp_
