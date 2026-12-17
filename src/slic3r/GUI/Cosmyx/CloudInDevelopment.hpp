#pragma once

// Temporary Cosmyx feature: until the Cosmyx cloud server ships, every cloud
// login and the embedded cloud pane show a "feature in development" message
// instead. All cloud logins funnel into GUI_App::ShowUserLogin(), the home page
// Login buttons into GUI_App::handle_web_request() and the home page Cloud entry
// into GUI_App::open_orca_cloud(); one hook line in each calls this header.
//
// Nothing else depends on it. Removing it takes deleting this header, the hook
// lines marked "// Cosmyx" that name it in GUI_App.cpp, the login side panel
// line in AppConfig.cpp, its line in localization/i18n/list.txt and the
// tests/CMakeLists.txt line, and cosmyx-src/cloud-in-development/.
//
// Header-only, so no upstream source list is edited.

#include <wx/defs.h>
#include <wx/string.h>

#include "slic3r/GUI/GUI_App.hpp"
#include "slic3r/GUI/I18N.hpp"
#include "slic3r/GUI/MainFrame.hpp"
#include "slic3r/GUI/MsgDialog.hpp"
#include "slic3r/GUI/WebViewDialog.hpp"

namespace Slic3r {
namespace GUI {
namespace Cosmyx {

inline void show_cloud_in_development_message()
{
    // TRN Title of the message shown instead of the cloud login. "Cosmyx Cloud" is a product name: keep it in English.
    const wxString title = _L("Cosmyx Cloud");
    // TRN Message shown instead of the cloud login, which is not available yet.
    const wxString message = _L("This feature is in development. It will be available in a future version.");
    MessageDialog dlg(wxGetApp().mainframe, message, title, wxOK | wxICON_INFORMATION | wxCENTRE);
    dlg.ShowModal();
}

// Shows the message in place of the cloud login and returns true, so the
// caller skips the login. With deferred set, the message is shown on the next
// event loop iteration, for callers running inside a WebView message handler.
inline bool show_cloud_in_development(bool deferred = false)
{
    if (deferred)
        wxGetApp().CallAfter([] { show_cloud_in_development_message(); });
    else
        show_cloud_in_development_message();
    return true;
}

// Keeps the embedded cloud pane closed: its sign-in form is a cloud login too.
// The home page has already switched to cloud mode when it asks for the pane,
// so it is taken back to its Recent board, then the message is shown. Always
// deferred, as the pane is opened from WebView message handlers.
inline bool block_cloud_pane()
{
    wxGetApp().CallAfter([] {
        // GotoMenu leaves the page's cloud mode and selects the board, so the
        // Cloud entry does not stay highlighted over an empty pane.
        if (WebViewPanel* home = WebViewPanel::if_built())
            home->RunScript("GotoMenu('recent')");
        show_cloud_in_development_message();
    });
    return true;
}

} // namespace Cosmyx
} // namespace GUI
} // namespace Slic3r
