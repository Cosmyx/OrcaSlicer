#pragma once

// "Is the selected printer a Cosmyx machine?" for the GUI. Detection is
// Slic3r::Cosmyx::is_cosmyx_printer() (libslic3r/Cosmyx/CosmyxMachine.hpp)
// applied to the application's preset bundle.
//
// Every printer change reaches Tab::on_presets_changed() of the printer tab:
// selecting a printer in the sidebar or the tab, saving, deleting or detaching
// a preset, the config wizard, and the first load at startup
// (GUI_App::load_current_presets() runs after the plater exists, so the early
// plater() == nullptr return of on_presets_changed() does not skip it). One
// hook line there, right after wxGetApp().switch_printer_agent(), calls
// notify_printer_changed(). Subscribers hear the first value and each flip,
// never an unchanged value.
//
// Cosmyx-only features (the Cosmyx 3D models submenu, the Cosmyx printer
// connection page) subscribe here instead of hooking Tab.cpp themselves.
//
// Header-only, so no upstream source list has to be edited to compile it. The
// notifier lives in an inline function, which C++17 guarantees to be one
// instance across every translation unit that includes this header.
//
// Removing it takes deleting the two lines marked Cosmyx in Tab.cpp, this
// file, FlipNotifier.hpp, libslic3r/Cosmyx/CosmyxMachine.hpp, the hook line
// in tests/CMakeLists.txt and cosmyx-src/machine-detection/, after the
// features that subscribe to it.

#include <functional>
#include <utility>

#include "libslic3r/Cosmyx/CosmyxMachine.hpp"
#include "libslic3r/PresetBundle.hpp"
#include "slic3r/GUI/Cosmyx/FlipNotifier.hpp"
#include "slic3r/GUI/GUI_App.hpp"

namespace Slic3r {
namespace GUI {
namespace Cosmyx {

// The process-wide notifier of the Cosmyx machine flag. Main thread only, like
// every caller of the hook.
inline FlipNotifier& printer_is_cosmyx_notifier()
{
    static FlipNotifier instance;
    return instance;
}

// True when the edited printer preset of wxGetApp().preset_bundle belongs to
// the Cosmyx vendor bundle. False while no preset bundle exists.
inline bool current_printer_is_cosmyx()
{
    const PresetBundle* bundle = wxGetApp().preset_bundle;
    return bundle != nullptr && Slic3r::Cosmyx::is_cosmyx_printer(*bundle);
}

// Calls listener with the new flag on the first notification and on each
// flip. The listener is not called on subscription: read
// current_printer_is_cosmyx() for the current state when building the UI.
inline FlipNotifier::Handle subscribe_printer_is_cosmyx(std::function<void(bool)> listener)
{
    return printer_is_cosmyx_notifier().subscribe(std::move(listener));
}

inline void unsubscribe_printer_is_cosmyx(FlipNotifier::Handle handle)
{
    printer_is_cosmyx_notifier().unsubscribe(handle);
}

// Re-reads the flag and notifies the subscribers when it changed since the
// previous call (the first call always notifies). Called by the Tab.cpp hook.
inline void notify_printer_changed()
{
    printer_is_cosmyx_notifier().update(current_printer_is_cosmyx());
}

} // namespace Cosmyx
} // namespace GUI
} // namespace Slic3r
