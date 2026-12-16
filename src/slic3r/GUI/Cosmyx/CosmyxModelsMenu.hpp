#pragma once

// The "Cosmyx 3D Models" submenu of the empty-space and plate context menus:
// Dual Head calibration models, Single Head ones and handy models (catalogue
// and preset logic in CosmyxModels.hpp).
//
// Hooks. GUI_Factories.cpp carries three lines marked Cosmyx and nothing else:
// the include of this file, and one call of append_models_submenu() right after
// the "Add Handy models" item in MenuFactory::create_default_menu() and in
// MenuFactory::create_plate_menu(). The include names this header rather than
// a shared Cosmyx header, so no other Cosmyx feature edits the same line.
//
// Idempotence. MenuFactory::update_default_menu() rebuilds the default menu in
// place: it destroys the items it knows by label and calls
// create_default_menu() again. append_models_submenu() therefore remembers the
// item it added to each menu and destroys it before adding a new one, so
// update_default_menu() needs no hook. Items are found by id, never by their
// translated label, and every build takes a fresh id, so the update-UI handler
// bound for an older item never reaches the new one.
//
// Cosmyx machines only. The models are made for Cosmyx printers, so the
// submenu is hidden (not greyed out) while the selected printer is not a
// Cosmyx machine. MenuFactory builds its menus once and right-click shows the
// prebuilt menu, so a printer change edits the built menus instead of a check
// at popup time, which would need more upstream lines. Each menu keeps a slot:
// the parent window, the id of the item appended just before the call (the
// anchor, "Add Handy models"), the index the submenu took, and the submenu id
// while shown. The submenu follows the flag of CosmyxMachineHook.hpp: on a
// flip to another printer it is destroyed, on a flip back it is rebuilt right
// after its anchor (ModelsMenuSlot.hpp), and it is left out from the start when
// the first printer is not a Cosmyx machine. Rebuilding rather than detaching
// keeps no menu item alive outside a menu. The slots of a parent window are
// forgotten when that window is destroyed: the menus are MenuFactory members
// that die with the plater inside it.
//
// The menu item and its group submenus show the Cosmyx icon on every OS, with
// no platform check, as upstream passes its own menu icons.
//
// Header-only and included by GUI_Factories.cpp only, so no upstream source
// list is edited. Removing the feature takes deleting the three lines marked
// Cosmyx in GUI_Factories.cpp, the lines this feature adds to
// localization/i18n/list.txt and tests/CMakeLists.txt, this file,
// CosmyxModels.hpp, ModelsMenuSlot.hpp, resources/cosmyx/models/,
// resources/cosmyx/calibration/, resources/cosmyx/images/menu_add_part_cosmyx.svg
// and cosmyx-src/models-menu/.

#include <cmath>
#include <cstddef>
#include <exception>
#include <iterator>
#include <map>
#include <set>
#include <string>
#include <vector>

#include <boost/filesystem/path.hpp>
#include <boost/log/trivial.hpp>

#include <wx/defs.h>
#include <wx/event.h>
#include <wx/menu.h>
#include <wx/menuitem.h>
#include <wx/string.h>
#include <wx/window.h>

// The GUI translation macros come first, so CosmyxModels.hpp uses their L().
#include "slic3r/GUI/I18N.hpp"

#include "libslic3r/Config.hpp"
#include "libslic3r/Format/ProjectStrategy.hpp"
#include "libslic3r/Format/bbs_3mf.hpp"
#include "libslic3r/Model.hpp"
#include "libslic3r/Preset.hpp"
#include "libslic3r/PresetBundle.hpp"
#include "libslic3r/PrintConfig.hpp"
#include "libslic3r/Utils.hpp"

#include "slic3r/GUI/GLCanvas3D.hpp"
#include "slic3r/GUI/GUI_App.hpp"
#include "slic3r/GUI/GUI_ObjectList.hpp"
#include "slic3r/GUI/MsgDialog.hpp"
#include "slic3r/GUI/Plater.hpp"
#include "slic3r/GUI/Tab.hpp"
#include "slic3r/GUI/format.hpp"
#include "slic3r/GUI/wxExtensions.hpp"

#include "slic3r/GUI/Cosmyx/CosmyxMachineHook.hpp"
#include "slic3r/GUI/Cosmyx/CosmyxModels.hpp"
#include "slic3r/GUI/Cosmyx/ModelsMenuSlot.hpp"

namespace Slic3r {
namespace GUI {
namespace Cosmyx {

namespace models_menu_detail {

inline boost::filesystem::path resource_path(const std::string& rel_path)
{
    // rel_path uses '/' separators, which boost::filesystem accepts on every OS.
    return (boost::filesystem::path(Slic3r::resources_dir()) / boost::filesystem::path(rel_path)).make_preferred();
}

// The icon loader reads <resources>/images/<name>.svg, or <name>.svg itself
// when that file exists, so the icon is passed by its full path.
inline std::string menu_icon() { return resource_path(models_menu_icon_rel_path()).string(); }

inline DynamicPrintConfig& edited_print_config() { return wxGetApp().preset_bundle->prints.get_edited_preset().config; }

inline void refresh_print_tab()
{
    if (Tab* tab = wxGetApp().get_tab(Preset::TYPE_PRINT)) {
        tab->update_dirty();
        tab->reload_config();
    }
}

// The two buttons of both calibration dialogs.
inline wxString yes_no_footer()
{
    return _L("Yes - Change these settings automatically\nNo  - Do not change these settings for me");
}

inline void suggest_zero_infill_direction()
{
    DynamicPrintConfig& config = edited_print_config();
    if (!needs_zero_infill_direction(config))
        return;

    const wxString msg_text = _L("This calibration model works best with infill directions set to 0 degrees. "
                                 "For optimal calibration results, it is advisable to set both "
                                 "'Sparse infill direction' and 'Solid infill direction' to 0.") +
                              "\n" + yes_no_footer();
    MessageDialog dialog(wxGetApp().plater(), msg_text, _L("Calibration Suggestion"), wxICON_WARNING | wxYES | wxNO);
    if (dialog.ShowModal() == wxID_YES) {
        config.set_key_value("infill_direction", new ConfigOptionFloat(0.));
        config.set_key_value("solid_infill_direction", new ConfigOptionFloat(0.));
        refresh_print_tab();
    }
    wxGetApp().plater()->update();
}

// Offers the preset's base settings; only the keys that differ from the print
// preset are changed when the user accepts.
inline void suggest_base_settings(const CalibrationPreset& preset)
{
    DynamicPrintConfig&            config = edited_print_config();
    const std::vector<std::string> keys   = differing_keys(preset.base, config);
    if (keys.empty())
        return;

    // The message names the three settings the shipped preset sets, one
    // complete line each; a value the preset leaves out is shown as it is in
    // the print preset.
    auto value_of = [&](const char* key) -> const ConfigOption* {
        const ConfigOption* opt = preset.base.option(key);
        return opt != nullptr ? opt : config.option(key);
    };
    auto degrees = [&](const char* key) {
        const ConfigOption* opt = value_of(key);
        return opt != nullptr ? int(std::lround(opt->getFloat())) : 0;
    };
    const ConfigOption* one_wall = value_of("only_one_wall_first_layer");

    wxString msg_text = _L("This calibration model works best with specific infill settings.\n"
                           "For optimal calibration results, it is advisable to set:");
    // TRN %1% is an angle in degrees, for example 90.
    msg_text += "\n" + format_wxstr(_L("- Sparse infill direction: %1% degrees"), degrees("infill_direction"));
    // TRN %1% is an angle in degrees, for example 90.
    msg_text += "\n" + format_wxstr(_L("- Solid infill direction: %1% degrees"), degrees("solid_infill_direction"));
    msg_text += "\n" + ((one_wall != nullptr && one_wall->getBool()) ? _L("- Only one wall on first layer: enabled")
                                                                     : _L("- Only one wall on first layer: disabled"));
    msg_text += "\n\n" + yes_no_footer();

    MessageDialog dialog(wxGetApp().plater(), msg_text, _L("Calibration Suggestion"), wxICON_WARNING | wxYES | wxNO);
    if (dialog.ShowModal() == wxID_YES) {
        config.apply_only(preset.base, keys);
        refresh_print_tab();
    }
}

// Replaces the modifiers of the objects that were just loaded, and only those:
// objects already on the plate keep theirs. One undo snapshot.
inline void apply_preset_to_loaded_objects(const CalibrationPreset& preset, const std::vector<size_t>& loaded)
{
    Plater* plater = wxGetApp().plater();
    Model&  model  = plater->model();
    std::vector<size_t> changed;
    for (size_t idx : loaded)
        if (idx < model.objects.size())
            changed.push_back(idx);
    if (changed.empty() || preset.boxes.empty())
        return;

    plater->take_snapshot(_u8L("Add Cosmyx calibration modifiers"));
    for (size_t idx : changed) {
        ModelObject& object = *model.objects[idx];
        apply_calibration_modifiers(object, preset);
        // Backup of the object mesh, as every Orca volume edit does.
        Slic3r::save_object_mesh(object);
        plater->changed_object(int(idx));
        wxGetApp().obj_list()->add_volumes_to_object_in_list(idx);
    }
    wxGetApp().obj_list()->update_selections();
    plater->get_view3D_canvas3D()->reload_scene(true);
    plater->update();
}

inline void load_model(const CosmyxModel& model)
{
    Plater* plater = wxGetApp().plater();
    if (plater == nullptr)
        return;

    const std::vector<boost::filesystem::path> files  = { resource_path(model.rel_path) };
    const std::vector<size_t>                  loaded = plater->load_files(files, LoadStrategy::LoadModel);
    if (loaded.empty())
        return;

    switch (model.action) {
    case ModelAction::Load: break;
    case ModelAction::SuggestZeroInfillDirection: wxGetApp().CallAfter([] { suggest_zero_infill_direction(); }); break;
    case ModelAction::ApplyCalibrationPreset: {
        const std::string preset_path = resource_path(model.preset_rel_path).string();
        wxGetApp().CallAfter([preset_path, loaded] {
            CalibrationPreset preset;
            try {
                preset = load_calibration_preset(preset_path);
            } catch (const std::exception& e) {
                BOOST_LOG_TRIVIAL(error) << "Cosmyx: " << e.what();
                return;
            }
            suggest_base_settings(preset);
            apply_preset_to_loaded_objects(preset, loaded);
        });
        break;
    }
    }
}

// Builds the "Cosmyx 3D Models" submenu into menu at insert_pos (wxNOT_FOUND:
// at the end) and returns its item. Every call takes a fresh id.
inline wxMenuItem* build_models_submenu(wxMenu* menu, wxWindow* parent, int insert_pos)
{
    const std::string icon        = menu_icon();
    auto*             models_menu = new wxMenu;
    for (ModelGroup group : model_groups()) {
        auto* group_menu = new wxMenu;
        const std::vector<CosmyxModel>& models = cosmyx_models();
        for (size_t i = 0; i < models.size(); ++i) {
            if (models[i].group != group)
                continue;
            append_menu_item(group_menu, wxID_ANY, _(models[i].label), "",
                             [i](wxCommandEvent&) { load_model(cosmyx_models()[i]); }, "", menu);
        }
        append_submenu(models_menu, group_menu, wxID_ANY, _(group_label(group)), "", icon, []() { return true; }, parent);
    }
    return append_submenu(menu, models_menu, wxID_ANY, _(models_menu_label()), "", icon, []() { return true; }, parent,
                          insert_pos);
}

// Where the submenu of one menu lives.
struct MenuSlot
{
    wxWindow*   parent      = nullptr;
    // Id of the item the submenu followed when appended ("Add Handy models"),
    // wxID_NONE for an empty menu. Ids come from wxNewId() and are never
    // reused, so a stale id matches no item.
    int         anchor_id   = wxID_NONE;
    // Index the submenu took when appended, used when the anchor is gone.
    std::size_t saved_index = 0;
    // Id of the submenu item while it is in the menu, wxID_NONE while hidden.
    int         item_id     = wxID_NONE;
};

inline std::map<wxMenu*, MenuSlot>& menu_slots()
{
    static std::map<wxMenu*, MenuSlot> slots;
    return slots;
}

inline void show_in_slot(wxMenu* menu, MenuSlot& slot)
{
    if (slot.item_id != wxID_NONE)
        return;
    std::vector<int> ids;
    for (wxMenuItem* item : menu->GetMenuItems())
        ids.push_back(item->GetId());
    const std::size_t pos = slot_insert_position(ids, slot.anchor_id, slot.saved_index);
    slot.item_id = build_models_submenu(menu, slot.parent, int(pos))->GetId();
}

inline void hide_slot(wxMenu* menu, MenuSlot& slot)
{
    if (slot.item_id == wxID_NONE)
        return;
    // Found by id, never by its translated label. Destroy() also deletes the
    // submenu.
    if (wxMenuItem* item = menu->FindChildItem(slot.item_id))
        menu->Destroy(item);
    slot.item_id = wxID_NONE;
}

inline void apply_printer_is_cosmyx(bool is_cosmyx)
{
    for (auto& [menu, slot] : menu_slots()) {
        if (is_cosmyx)
            show_in_slot(menu, slot);
        else
            hide_slot(menu, slot);
    }
}

// Subscribes once to the Cosmyx machine flag, and forgets the menus of a
// parent window when it is destroyed, so a later printer change never reaches
// them.
inline void track(wxWindow* parent)
{
    static bool subscribed = false;
    if (!subscribed) {
        subscribed = true;
        subscribe_printer_is_cosmyx(apply_printer_is_cosmyx);
    }
    if (parent == nullptr)
        return;
    static std::set<wxWindow*> watched;
    if (!watched.insert(parent).second)
        return;
    parent->Bind(wxEVT_DESTROY, [parent](wxWindowDestroyEvent& evt) {
        if (evt.GetEventObject() == parent) {
            auto& slots = menu_slots();
            for (auto it = slots.begin(); it != slots.end();)
                it = it->second.parent == parent ? slots.erase(it) : std::next(it);
            watched.erase(parent);
        }
        evt.Skip();
    });
}

} // namespace models_menu_detail

// Appends the "Cosmyx 3D Models" submenu to `menu`, right after the item
// appended just before this call, while the selected printer is a Cosmyx
// machine; see the top of this file. `parent` is the window that updates the
// menu items (MenuFactory's parent).
inline void append_models_submenu(wxMenu* menu, wxWindow* parent)
{
    using namespace models_menu_detail;
    if (menu == nullptr)
        return;
    track(parent);

    // Idempotence: drop the item a previous call added to this menu, then take
    // the slot again after the item appended just before this call.
    auto& slots = menu_slots();
    if (const auto it = slots.find(menu); it != slots.end()) {
        hide_slot(menu, it->second);
        slots.erase(it);
    }

    MenuSlot slot;
    slot.parent      = parent;
    slot.saved_index = menu->GetMenuItemCount();
    if (slot.saved_index > 0)
        slot.anchor_id = menu->FindItemByPosition(slot.saved_index - 1)->GetId();
    // Left out from the start on a printer that is not a Cosmyx machine; the
    // first preset load at startup then confirms or flips it.
    if (current_printer_is_cosmyx())
        slot.item_id = build_models_submenu(menu, parent, wxNOT_FOUND)->GetId();
    slots[menu] = slot;
}

} // namespace Cosmyx
} // namespace GUI
} // namespace Slic3r
