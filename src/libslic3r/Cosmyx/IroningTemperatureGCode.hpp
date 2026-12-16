#pragma once

// G-code side of the Cosmyx per-filament ironing temperature (see IroningTemperature.hpp).
// Header-only and included by GCode.cpp alone, so the G-code generator is never pulled into
// the tools that only link PrintConfig.cpp.
//
// GCode.cpp calls it from three hook lines:
// - _extrude_piece(), before the role of the path is recorded: switches to the ironing
//   temperature when ironing starts, and back to the print temperature when it ends;
// - set_extruder(), right after the tool change retraction, and
// - WipeTowerIntegration::tool_change(), first thing: neither goes through _extrude_piece(),
//   so a tool that ironed last would otherwise keep its ironing temperature until it is
//   selected again, and print its wipe tower block at it.
// Both tool change hooks run before the T / M1020 line and the tower's NOZZLE_CHANGE
// markers, which the multi-nozzle pre-cooling pass uses as anchors: its M104 lands after
// the restore, so the restore never undoes the pre-cooling.
//
// The hooks keep no state, so on several nozzles a restore may be emitted twice with the
// same value. Known limit: if the first path after a tool change is itself ironing, the
// incoming tool irons at its print temperature (the role does not change).

#include <algorithm>
#include <cstddef>
#include <string>

#include "libslic3r/Cosmyx/IroningTemperature.hpp"
#include "libslic3r/Extruder.hpp"
#include "libslic3r/ExtrusionEntity.hpp"
#include "libslic3r/GCode.hpp"
#include "libslic3r/GCodeWriter.hpp"
#include "libslic3r/PrintConfig.hpp"

namespace Slic3r {
namespace Cosmyx {

// Print temperature of filament_id, as GCode::set_extruder() picks it: the first layer
// temperature on the first layer, the normal one elsewhere. Each falls back on the other
// when it is 0, and 0 is returned when both are, so the caller never turns the heater off.
inline int ironing_print_temperature(const GCode& gcodegen, unsigned int filament_id, bool first_layer)
{
    // Nozzle temperatures are variant-expanded, so they use the filament's config column.
    const size_t fi          = gcodegen.get_filament_config_index(int(filament_id));
    const int    initial     = gcodegen.config().nozzle_temperature_initial_layer.get_at(fi);
    const int    normal      = gcodegen.config().nozzle_temperature.get_at(fi);
    const int    temperature = first_layer ? initial : normal;
    return temperature > 0 ? temperature : std::max(0, first_layer ? normal : initial);
}

// M104 without waiting: a wait would park the nozzle over the top surface and ooze on it.
inline std::string ironing_set_temperature(const GCode& gcodegen, int temperature, unsigned int filament_id)
{
    if (temperature <= 0)
        return std::string();
    return gcodegen.writer().set_temperature(unsigned(temperature), false, int(filament_id));
}

// G-code to emit before a path of role `to` that follows a path of role `from`, for the
// filament gcodegen prints with. `from` must be GCode::m_last_extrusion_role, which only
// _extrude_piece() writes: the processor role is forced to erWipeTower by the tower code.
inline std::string ironing_temperature_gcode(const GCode& gcodegen, const DynamicPrintConfig& full, ExtrusionRole from,
                                             ExtrusionRole to, bool first_layer)
{
    const Extruder* filament = gcodegen.writer().filament();
    if (filament == nullptr || from == to)
        return std::string();
    const unsigned int id = filament->id();

    if (to == erIroning)
        return ironing_set_temperature(gcodegen, ironing_temperature(full, id), id);

    // Leaving ironing. After a tool change the last ironing path may belong to another
    // filament, whose ironing temperature this one may not share: on a single nozzle the
    // heater is still at that temperature. So restore whenever any filament irons at its own
    // temperature; on a multi-tool printer that costs at most one redundant command.
    if (from == erIroning && any_ironing_temperature(full))
        return ironing_set_temperature(gcodegen, ironing_print_temperature(gcodegen, id, first_layer), id);

    return std::string();
}

// G-code to emit before a tool change or a wipe tower block while `last_role` is the role of
// the last path gcodegen printed: if that path ironed at the current filament's ironing
// temperature, the current tool goes back to its print temperature.
inline std::string ironing_temperature_toolchange_gcode(const GCode& gcodegen, const DynamicPrintConfig& full,
                                                        ExtrusionRole last_role, bool first_layer)
{
    const Extruder* filament = gcodegen.writer().filament();
    if (filament == nullptr || last_role != erIroning)
        return std::string();
    const unsigned int id = filament->id();
    if (ironing_temperature(full, id) <= 0)
        return std::string();
    return ironing_set_temperature(gcodegen, ironing_print_temperature(gcodegen, id, first_layer), id);
}

} // namespace Cosmyx
} // namespace Slic3r
