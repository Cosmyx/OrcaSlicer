#pragma once

// A cached boolean that calls its listeners only when the value flips. The
// Cosmyx machine hook (CosmyxMachineHook.hpp) feeds it the "selected printer
// is a Cosmyx machine" flag every time the printer presets change, and the GUI
// features gated on Cosmyx machines subscribe to it.
//
// Header-only and free of wxWidgets and libslic3r, so it needs no upstream
// source list edit and its tests build without the GUI library.

#include <algorithm>
#include <cstddef>
#include <functional>
#include <optional>
#include <utility>
#include <vector>

namespace Slic3r {
namespace GUI {
namespace Cosmyx {

class FlipNotifier
{
public:
    using Listener = std::function<void(bool)>;
    // 0 is never handed out, so a zero handle stands for "not subscribed".
    using Handle = std::size_t;

    // Adds a listener. It is not called here: the caller reads the current
    // value itself, the notifier only reports changes.
    Handle subscribe(Listener listener)
    {
        const Handle handle = m_next_handle++;
        m_listeners.emplace_back(handle, std::move(listener));
        return handle;
    }

    // Removes a listener. Unknown or already removed handles are ignored.
    void unsubscribe(Handle handle)
    {
        m_listeners.erase(std::remove_if(m_listeners.begin(), m_listeners.end(),
                                         [handle](const Entry& entry) { return entry.first == handle; }),
                          m_listeners.end());
    }

    // Records value. The first value ever recorded, and any value that differs
    // from the previous one, calls every listener with it and returns true; an
    // unchanged value calls nobody and returns false. Listeners may subscribe
    // or unsubscribe from inside the call: the listeners called are the ones
    // subscribed when update() started, minus those removed meanwhile.
    bool update(bool value)
    {
        if (m_value.has_value() && *m_value == value)
            return false;
        m_value = value;

        // Iterate over a snapshot of the handles, so a listener that subscribes
        // or unsubscribes does not invalidate the loop, and look each one up
        // again so a listener removed by an earlier one is skipped.
        std::vector<Handle> handles;
        handles.reserve(m_listeners.size());
        for (const Entry& entry : m_listeners)
            handles.push_back(entry.first);
        for (const Handle handle : handles) {
            const auto it = std::find_if(m_listeners.begin(), m_listeners.end(),
                                         [handle](const Entry& entry) { return entry.first == handle; });
            if (it == m_listeners.end())
                continue;
            // Copy: the listener may unsubscribe itself while it runs.
            const Listener listener = it->second;
            if (listener)
                listener(value);
        }
        return true;
    }

    // The last recorded value, empty before the first update().
    std::optional<bool> value() const { return m_value; }
    std::size_t         listener_count() const { return m_listeners.size(); }

private:
    using Entry = std::pair<Handle, Listener>;

    std::optional<bool> m_value;
    std::vector<Entry>  m_listeners;
    Handle              m_next_handle = 1;
};

} // namespace Cosmyx
} // namespace GUI
} // namespace Slic3r
