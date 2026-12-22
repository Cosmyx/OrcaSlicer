#pragma once

// Cooling pass side of the Cosmyx tool change fan order. CoolingBuffer.cpp
// includes this header through a single hook line. Header-only, so the
// libslic3r source list is not edited.
//
// Why: on printers with one part cooling fan per tool (Klipper toolchangers,
// IDEX), M106 drives the fan of the active tool. The cooling pass used to write
// the new tool's fan speed, and the ;_FORCE_RESUME_FAN_SPEED resume that the
// tool change G-code places right before the Tn, ahead of the Tn itself, so the
// command landed on the tool being parked.
//
// To remove: delete this file and the lines marked "Cosmyx" in
// src/libslic3r/GCode/CoolingBuffer.cpp, moving the Tn append back to the end of
// the tool change branch and restoring "need_set_fan = true;" in the resume
// branch.

#include <charconv>
#include <string_view>
#include <system_error>

namespace Slic3r {
namespace Cosmyx {

// Whether `next_line`, the G-code that follows a ";_FORCE_RESUME_FAN_SPEED"
// tag, starts with a tool change the cooling pass acts on: `prefix` followed by
// a tool number below `tool_count` that differs from `current_tool`. These are
// the conditions CoolingBuffer::parse_layer_gcode() uses to make a line
// TYPE_SET_TOOL. When it holds, the resume is held back and the fan speed is
// written after the Tn, for the new tool.
inline bool resume_waits_for_tool_change(std::string_view next_line, std::string_view prefix, unsigned int current_tool,
                                         unsigned int tool_count)
{
    if (prefix.empty() || next_line.substr(0, prefix.size()) != prefix)
        return false;
    const std::string_view line = next_line.substr(0, next_line.find('\n'));
    // Same parse as parse_layer_gcode(): only a missing number rejects the
    // line, an out of range one reads as tool 0.
    unsigned int tool = 0;
    const auto   ret  = std::from_chars(line.data() + prefix.size(), line.data() + line.size(), tool);
    if (ret.ec == std::errc::invalid_argument)
        return false;
    return tool < tool_count && tool != current_tool;
}

} // namespace Cosmyx
} // namespace Slic3r
