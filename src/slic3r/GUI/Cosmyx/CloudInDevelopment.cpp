#include "CloudInDevelopment.hpp"

#include <wx/event.h>
#include <wx/defs.h>
#include <wx/string.h>

#include "logic/CloudInDevelopment.hpp"
#include "slic3r/GUI/GUI_App.hpp"
#include "slic3r/GUI/I18N.hpp"
#include "slic3r/GUI/MainFrame.hpp"
#include "slic3r/GUI/MsgDialog.hpp"
#include "slic3r/GUI/WebViewDialog.hpp"

namespace Slic3r {
namespace GUI {
namespace Cosmyx {

namespace {

void show_message()
{
    // TRN Title of the message shown instead of the cloud login. "Cosmyx Cloud" is a product name: keep it in English.
    const wxString title = _L("Cosmyx Cloud");
    // TRN Message shown instead of the cloud login, which is not available yet.
    const wxString message = _L("This feature is in development. It will be available in a future version.");
    MessageDialog dlg(wxGetApp().mainframe, message, title, wxOK | wxICON_INFORMATION | wxCENTRE);
    dlg.ShowModal();
}

} // namespace

bool show_cloud_in_development(bool deferred)
{
    if (!cloud_login_in_development())
        return false;
    if (deferred)
        wxGetApp().CallAfter([] { show_message(); });
    else
        show_message();
    return true;
}

bool block_cloud_pane()
{
    if (!cloud_login_in_development())
        return false;
    wxGetApp().CallAfter([] {
        // GotoMenu leaves the page's cloud mode and selects the board, so the cloud entry
        // does not stay highlighted over an empty pane.
        if (WebViewPanel* home = WebViewPanel::if_built())
            home->RunScript("GotoMenu('recent')");
        show_message();
    });
    return true;
}

} // namespace Cosmyx
} // namespace GUI
} // namespace Slic3r
