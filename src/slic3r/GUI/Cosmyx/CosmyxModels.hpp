#pragma once

// Catalogue of the Cosmyx 3D models shipped under <resources>/cosmyx/ and the
// wxWidgets-free logic behind their menu: the calibration preset file (base
// print settings plus modifier boxes) and how it is applied to a model object.
// The menu itself is CosmyxModelsMenu.hpp.
//
// wxWidgets-free and header-only: it links with libslic3r only, so the Catch2
// tests in cosmyx-src/models-menu/tests read it without libslic3r_gui, and no
// upstream source list is edited to compile it.
//
// Resource layout. Every file lives in resources/cosmyx/, a folder upstream
// does not have, and the whole resources/ folder is installed on Windows,
// macOS and Linux, so nothing is installed by hand. The files are the ones of
// the previous Cosmyx branch, byte for byte, renamed to lowercase names with
// underscores and no spaces, safe on every file system:
//   - cosmyx/models/: cosmyx_cube.3mf, cube_bi_couleur.3mf,
//     support_bobine_droit.3mf, control_tension_belt.stl;
//   - cosmyx/models/calibration/: calage_1_nova.3mf, calage_1_sndt.3mf,
//     calage_2_sndt.3mf, calage_3_sndt.3mf;
//   - cosmyx/calibration/calage_3_modifiers.json (the Calage 3 preset);
//   - cosmyx/images/menu_add_part_cosmyx.svg (the menu icon, loaded by its
//     full path because the icon loader looks in resources/images/ only).
// Projects are not tied to these paths: a model is loaded as geometry and the
// project keeps no link to its file.
//
// Labels. The model labels keep the msgids of the previous Cosmyx branch
// ("Calage 1 SNDT" has no "Cosmyx" prefix, as before). They are marked with
// L() for xgettext and translated by the menu when shown. This file is listed
// in localization/i18n/list.txt and its translations are in
// cosmyx-src/models-menu/I18N.json.
//
// The Cosmyx models are reachable from the context menus only: listing them in
// the command palette, as upstream does for its handy models, would take one
// call over cosmyx_models() in the palette loop, which needs an upstream hook.

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include <Eigen/Geometry>
#include "nlohmann/json.hpp"

#include "libslic3r/Config.hpp"
#include "libslic3r/LocalesUtils.hpp"
#include "libslic3r/Model.hpp"
#include "libslic3r/Point.hpp"
#include "libslic3r/PrintConfig.hpp"
#include "libslic3r/TriangleMesh.hpp"
#include "libslic3r/libslic3r.h"

// L() marks a string for xgettext. In the GUI module slic3r/GUI/I18N.hpp
// defines it as the same identity macro; elsewhere this file defines it for
// its own use and drops it at the end, so libslic3r/I18N.hpp, which refuses a
// macro L, can still be included after this file.
#ifndef L
#define COSMYX_MODELS_DEFINED_L
#define L(s) s
#endif

namespace Slic3r {
namespace GUI {
namespace Cosmyx {

// Submenus of the "Cosmyx 3D Models" menu, in display order.
enum class ModelGroup
{
    DualHead,
    SingleHead,
    Handy,
};

// What the menu does once the model file is loaded.
enum class ModelAction
{
    // Load only.
    Load,
    // Offer to set the infill directions of the print preset to 0 degrees.
    SuggestZeroInfillDirection,
    // Offer the preset's base print settings, then replace the modifiers of
    // the loaded objects with the preset's boxes.
    ApplyCalibrationPreset,
};

struct CosmyxModel
{
    // Stable identifier, never shown.
    const char* key;
    ModelGroup  group;
    // English label, marked with L(); translated by the menu.
    const char* label;
    // Model file, relative to the resources folder, with '/' separators.
    const char* rel_path;
    ModelAction action;
    // Calibration preset (JSON), relative to the resources folder; only for
    // ModelAction::ApplyCalibrationPreset, empty otherwise.
    const char* preset_rel_path;
};

// Menu icon, relative to the resources folder, without the .svg extension.
inline const char* models_menu_icon_rel_path() { return "cosmyx/images/menu_add_part_cosmyx"; }

// Label of the top-level menu item.
inline const char* models_menu_label() { return L("Cosmyx 3D Models"); }

// Label of a group submenu.
inline const char* group_label(ModelGroup group)
{
    switch (group) {
    case ModelGroup::DualHead: return L("Calibration Models Dual Head");
    case ModelGroup::SingleHead: return L("Calibration Models Single Head");
    case ModelGroup::Handy: return L("Cosmyx Handy Models");
    }
    return "";
}

// Every group, in display order.
inline const std::vector<ModelGroup>& model_groups()
{
    static const std::vector<ModelGroup> groups = { ModelGroup::DualHead, ModelGroup::SingleHead, ModelGroup::Handy };
    return groups;
}

// Every model, grouped and in display order inside each group.
inline const std::vector<CosmyxModel>& cosmyx_models()
{
    static const std::vector<CosmyxModel> models = {
        { "calage_1_sndt", ModelGroup::DualHead, L("Calage 1 SNDT"), "cosmyx/models/calibration/calage_1_sndt.3mf",
          ModelAction::SuggestZeroInfillDirection, "" },
        { "calage_2_sndt", ModelGroup::DualHead, L("Cosmyx Calage 2 SNDT"), "cosmyx/models/calibration/calage_2_sndt.3mf",
          ModelAction::Load, "" },
        { "calage_3_sndt", ModelGroup::DualHead, L("Cosmyx Calage 3 SNDT"), "cosmyx/models/calibration/calage_3_sndt.3mf",
          ModelAction::ApplyCalibrationPreset, "cosmyx/calibration/calage_3_modifiers.json" },
        { "cube_bicolore", ModelGroup::DualHead, L("Cube Bicolore"), "cosmyx/models/cube_bi_couleur.3mf",
          ModelAction::Load, "" },
        { "calage_1_nova", ModelGroup::SingleHead, L("Cosmyx Calage 1 Nova"), "cosmyx/models/calibration/calage_1_nova.3mf",
          ModelAction::SuggestZeroInfillDirection, "" },
        { "cosmyx_cube", ModelGroup::SingleHead, L("Cosmyx Cube"), "cosmyx/models/cosmyx_cube.3mf",
          ModelAction::Load, "" },
        { "control_tension_belt", ModelGroup::Handy, L("Control Tension Belt"), "cosmyx/models/control_tension_belt.stl",
          ModelAction::Load, "" },
        { "support_bobine", ModelGroup::Handy, L("Support Bobine"), "cosmyx/models/support_bobine_droit.3mf",
          ModelAction::Load, "" },
    };
    return models;
}

// A modifier box of a calibration preset. The box is a cube of `size` (a
// negative component extends the box towards negative coordinates), rotated
// about X, then Y, then Z by `rotation_deg`, with `position` applied in the
// rotated frame, as the original Cosmyx menu did.
struct ModifierBox
{
    std::string        name;
    Vec3d              position{ Vec3d::Zero() };
    Vec3d              size{ Vec3d::Zero() };
    Vec3d              rotation_deg{ Vec3d::Zero() };
    // Settings of the modifier volume.
    DynamicPrintConfig config;
};

struct CalibrationPreset
{
    // Print settings the model expects in the print preset.
    DynamicPrintConfig       base;
    std::vector<ModifierBox> boxes;
};

namespace models_detail {

// Keys of a region that describe the box rather than a print option.
inline bool is_box_key(const std::string& key)
{
    return key == "name" || key == "position" || key == "size" || key == "rotation";
}

inline std::string value_to_config_string(const std::string& key, const nlohmann::json& value)
{
    if (value.is_boolean())
        return value.get<bool>() ? "1" : "0";
    if (value.is_number_integer())
        return std::to_string(value.get<long long>());
    if (value.is_number())
        return float_to_string_decimal_point(value.get<double>());
    if (value.is_string())
        return value.get<std::string>();
    throw std::runtime_error("calibration preset: unsupported value for option '" + key + "'");
}

// Stores one JSON value into the config, checked against the print config
// definition: values of the wrong type and unknown keys are refused.
// set_deserialize_strict() alone would not refuse an unknown key: the upstream
// legacy-name pass clears a key it does not know and only records it in the
// substitution context, so a typo in a preset would be dropped silently. The
// context is therefore read back here.
inline void set_option(DynamicPrintConfig& config, const std::string& key, const nlohmann::json& value)
{
    ConfigSubstitutionContext ctxt{ ForwardCompatibilitySubstitutionRule::Disable };
    try {
        config.set_deserialize(key, value_to_config_string(key, value), ctxt);
    } catch (const std::exception& e) {
        throw std::runtime_error("calibration preset: invalid option '" + key + "': " + e.what());
    }
    if (!ctxt.unrecogized_keys.empty())
        throw std::runtime_error("calibration preset: unknown option '" + key + "'");
}

inline Vec3d read_vec3(const nlohmann::json& region, const char* key)
{
    const auto it = region.find(key);
    if (it == region.end() || !it->is_array() || it->size() != 3)
        throw std::runtime_error(std::string("calibration preset: region needs a 3-number array '") + key + "'");
    Vec3d out;
    for (size_t i = 0; i < 3; ++i) {
        if (!(*it)[i].is_number())
            throw std::runtime_error(std::string("calibration preset: '") + key + "' must hold numbers");
        out[i] = (*it)[i].get<double>();
    }
    return out;
}

} // namespace models_detail

// Parses a calibration preset:
//   { "base_settings": { <print option>: <value>, ... },
//     "regions": [ { "name": "...", "position": [x,y,z], "size": [x,y,z],
//                    "rotation": [x,y,z], <print option>: <value>, ... } ] }
// Every other key of a region is a print option, checked against the print
// config definition. Throws std::runtime_error on malformed input or an
// unknown option.
inline CalibrationPreset parse_calibration_preset(const std::string& json_text)
{
    using nlohmann::json;
    json root;
    try {
        root = json::parse(json_text);
    } catch (const std::exception& e) {
        throw std::runtime_error(std::string("calibration preset: invalid JSON: ") + e.what());
    }
    if (!root.is_object())
        throw std::runtime_error("calibration preset: the root must be an object");

    CalibrationPreset preset;
    if (const auto base = root.find("base_settings"); base != root.end()) {
        if (!base->is_object())
            throw std::runtime_error("calibration preset: 'base_settings' must be an object");
        for (const auto& [key, value] : base->items())
            models_detail::set_option(preset.base, key, value);
    }

    if (const auto regions = root.find("regions"); regions != root.end()) {
        if (!regions->is_array())
            throw std::runtime_error("calibration preset: 'regions' must be an array");
        for (const json& region : *regions) {
            if (!region.is_object())
                throw std::runtime_error("calibration preset: every region must be an object");
            ModifierBox box;
            if (const auto name = region.find("name"); name != region.end() && name->is_string())
                box.name = name->get<std::string>();
            box.position     = models_detail::read_vec3(region, "position");
            box.size         = models_detail::read_vec3(region, "size");
            box.rotation_deg = models_detail::read_vec3(region, "rotation");
            for (size_t i = 0; i < 3; ++i)
                if (!std::isfinite(box.size[i]) || box.size[i] == 0.)
                    throw std::runtime_error("calibration preset: every size component must be non-zero");
            for (const auto& [key, value] : region.items())
                if (!models_detail::is_box_key(key))
                    models_detail::set_option(box.config, key, value);
            preset.boxes.push_back(std::move(box));
        }
    }
    return preset;
}

// Reads and parses a calibration preset file. Throws std::runtime_error.
inline CalibrationPreset load_calibration_preset(const std::string& path)
{
    std::ifstream file(path, std::ios::binary);
    if (!file)
        throw std::runtime_error("calibration preset: cannot open " + path);
    std::ostringstream text;
    text << file.rdbuf();
    return parse_calibration_preset(text.str());
}

// Mesh of a modifier box, in the object's coordinates. Its facets always face
// outwards, whatever the sign of the size components: a cube with a negative
// size would be built inside out (the original menu did), so it is built with
// the absolute size and shifted to span the same space.
inline TriangleMesh make_modifier_mesh(const ModifierBox& box)
{
    const Vec3d size = box.size.cwiseAbs();
    const Vec3d shift(std::min(box.size.x(), 0.), std::min(box.size.y(), 0.), std::min(box.size.z(), 0.));

    // Same transform as the original menu: rotate about X, then Y, then Z, and
    // translate in the rotated frame (Eigen post-multiplies).
    Transform3d transform = Transform3d::Identity();
    transform.rotate(Eigen::AngleAxisd(box.rotation_deg.x() * PI / 180., Vec3d::UnitX()));
    transform.rotate(Eigen::AngleAxisd(box.rotation_deg.y() * PI / 180., Vec3d::UnitY()));
    transform.rotate(Eigen::AngleAxisd(box.rotation_deg.z() * PI / 180., Vec3d::UnitZ()));
    transform.translate(box.position + shift);

    TriangleMesh mesh = make_cube(size.x(), size.y(), size.z());
    mesh.transform(transform);
    return mesh;
}

// True when the print config has a non-zero sparse or solid infill direction.
inline bool needs_zero_infill_direction(const DynamicPrintConfig& config)
{
    for (const char* key : { "infill_direction", "solid_infill_direction" })
        if (const ConfigOption* opt = config.option(key); opt != nullptr && opt->getFloat() != 0.)
            return true;
    return false;
}

// Keys of `wanted` whose value is missing from, or differs in, `current`. Only
// those keys are changed when the user accepts the base settings.
inline std::vector<std::string> differing_keys(const DynamicPrintConfig& wanted, const DynamicPrintConfig& current)
{
    std::vector<std::string> out;
    for (const std::string& key : wanted.keys()) {
        const ConfigOption* have = current.option(key);
        if (have == nullptr || *have != *wanted.option(key))
            out.push_back(key);
    }
    return out;
}

// Removes the parameter modifiers of the object and adds one modifier volume
// per box of the preset. Model parts and other volumes are left untouched.
// Returns the number of modifiers added.
//
// The menu calls it on the objects it has just loaded only, never on the
// objects the user already had on the plate (the original menu changed every
// object on the plate).
inline size_t apply_calibration_modifiers(ModelObject& object, const CalibrationPreset& preset)
{
    // Modifiers baked into the shipped file are replaced by the preset's boxes.
    // ModelObject::delete_volume() is not used: when one volume is left it
    // folds that volume's transform into the instances, which would move the
    // frame the boxes are placed in.
    auto& volumes = object.volumes;
    for (auto it = volumes.begin(); it != volumes.end();) {
        if ((*it)->type() == ModelVolumeType::PARAMETER_MODIFIER) {
            delete *it;
            it = volumes.erase(it);
        } else
            ++it;
    }

    for (const ModifierBox& box : preset.boxes) {
        ModelVolume* volume = object.add_volume(make_modifier_mesh(box), ModelVolumeType::PARAMETER_MODIFIER,
                                                false /* the box is already placed */);
        volume->name = box.name;
        volume->config.apply(box.config);
        // A modifier without an extruder setting is not initialised properly
        // by the object list; 0 means "inherit from the object".
        if (!volume->config.has("extruder"))
            volume->config.set_key_value("extruder", new ConfigOptionInt(0));
        volume->source.is_from_builtin_objects = true;
    }
    object.invalidate_bounding_box();
    return preset.boxes.size();
}

} // namespace Cosmyx
} // namespace GUI
} // namespace Slic3r

#ifdef COSMYX_MODELS_DEFINED_L
#undef L
#undef COSMYX_MODELS_DEFINED_L
#endif
