#pragma once

// Where a menu item that was taken out of a menu goes back in. The Cosmyx
// models submenu is removed from the context menus while the selected printer
// is not a Cosmyx machine, and put back right after the item it followed when
// it was first built ("Add Handy models"), not at the end of the menu.
//
// wxWidgets-free and header-only, so the Catch2 tests of
// cosmyx-src/models-menu/tests read it without libslic3r_gui.

#include <algorithm>
#include <cstddef>
#include <vector>

namespace Slic3r {
namespace GUI {
namespace Cosmyx {

// Position to insert at, given the ids of the items now in the menu in order:
// right after the item whose id is anchor_id when it is still there; else
// saved_index (where the item stood), clamped to the end of the menu.
inline std::size_t slot_insert_position(const std::vector<int>& item_ids, int anchor_id, std::size_t saved_index)
{
    const auto it = std::find(item_ids.begin(), item_ids.end(), anchor_id);
    if (it != item_ids.end())
        return std::size_t(it - item_ids.begin()) + 1;
    return std::min(saved_index, item_ids.size());
}

} // namespace Cosmyx
} // namespace GUI
} // namespace Slic3r
