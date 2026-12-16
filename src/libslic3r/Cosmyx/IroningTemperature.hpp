#pragma once

// Cosmyx per-filament ironing temperature: the option and its config side.
//
// The filament option filament_ironing_temperature sets the nozzle temperature used while a
// filament irons; 0, the default, keeps the print temperature, so existing profiles and
// projects print as before. It is not a member of the static PrintConfig structs (that
// would edit busy upstream lists), so it lives in print_config_def and in dynamic configs
// only, and is read by key.
//
// Header-only, so no source list is edited. PrintConfig.cpp includes it for two hook lines:
// the definition in PrintConfigDef::PrintConfigDef() and the range check in
// DynamicPrintConfig::validate(). It must not include GCode.hpp: PrintConfig.cpp is linked
// into every libslic3r tool. The G-code side is IroningTemperatureGCode.hpp.
//
// Removing the feature: delete this header and IroningTemperatureGCode.hpp, the lines
// marked "Cosmyx" that name them (PrintConfig.cpp, GCode.cpp, Preset.cpp, Tab.cpp,
// tests/CMakeLists.txt, localization/i18n/list.txt) and cosmyx-src/ironing-temperature/.
// Profiles that saved a value then hold an unknown key, which the loader ignores.

#include <algorithm>
#include <map>
#include <string>

#include "libslic3r/Config.hpp"
#include "libslic3r/I18N.hpp"
#include "libslic3r/PrintConfig.hpp"
#include "libslic3r/format.hpp"

namespace Slic3r {
namespace Cosmyx {

// Key of the per-filament ironing temperature option.
inline constexpr const char* ironing_temperature_key = "filament_ironing_temperature";

// Fills the definition of the option, which PrintConfigDef::PrintConfigDef() has just added
// with ConfigDef::add() (protected, so the call stays on the PrintConfig.cpp side).
// Not nullable: 0 already means "off". One value per filament, not per extruder variant:
// it is not listed in filament_options_with_variant, like the upstream ironing overrides.
inline void define_ironing_temperature(ConfigOptionDef* def)
{
    def->label      = L("Ironing temperature");
    def->full_label = L("Ironing temperature");
    def->tooltip    = L("Nozzle temperature while this filament irons. The nozzle goes back to the print "
                        "temperature once ironing is done. 0 means no change.");
    def->sidetext   = L(u8"\u2103" /* degrees Celsius */);
    def->min        = 0;
    def->max        = 500;
    def->mode       = comAdvanced;
    def->set_default_value(new ConfigOptionInts{0});
}

// Ironing temperature of filament_id in config, 0 when it is unset or the option is missing.
// The option is not variant-expanded, so it is indexed by filament id, not by config column.
inline int ironing_temperature(const DynamicPrintConfig& config, unsigned int filament_id)
{
    const auto* opt = config.option<ConfigOptionInts>(ironing_temperature_key);
    if (opt == nullptr || opt->values.empty())
        return 0;
    return std::max(0, opt->get_at(filament_id));
}

// True when at least one filament of config irons at its own temperature.
inline bool any_ironing_temperature(const DynamicPrintConfig& config)
{
    const auto* opt = config.option<ConfigOptionInts>(ironing_temperature_key);
    return opt != nullptr && std::any_of(opt->values.begin(), opt->values.end(), [](int t) { return t > 0; });
}

// Range check of the option. DynamicPrintConfig::validate() copies the config into a static
// FullPrintConfig before Slic3r::validate() walks its keys, which drops this option, so a
// profile, 3MF or CLI config holding 600 would reach the G-code as M104 S600. Adds the same
// "not in range" message as Slic3r::validate() unless errors already has an entry for the
// key, and returns errors.
inline std::map<std::string, std::string> validate_ironing_temperature(const DynamicPrintConfig& config,
                                                                       std::map<std::string, std::string> errors)
{
    const auto*            opt    = config.option<ConfigOptionInts>(ironing_temperature_key);
    const ConfigOptionDef* optdef = print_config_def.get(ironing_temperature_key);
    if (opt == nullptr || optdef == nullptr || errors.count(ironing_temperature_key) != 0)
        return errors;
    const bool out_of_range = std::any_of(opt->values.begin(), opt->values.end(),
                                          [optdef](int t) { return !optdef->is_value_valid(double(t)); });
    if (out_of_range)
        // The message of Slic3r::validate(), so it shares its translation.
        // TRN %1% is the current value, %2% and %3% the lowest and highest allowed values.
        errors.emplace(ironing_temperature_key,
                       Slic3r::format(_u8L("%1% not in range [%2%, %3%]"), opt->serialize(), optdef->min, optdef->max));
    return errors;
}

} // namespace Cosmyx
} // namespace Slic3r
