#pragma once

// Detection of a "Cosmyx machine": the selected printer preset belongs to the
// Cosmyx vendor bundle (resources/profiles/Cosmyx.json, so its vendor id is
// COSMYX_VENDOR_ID below).
//
// Upstream already resolves the vendor of a preset:
// PresetCollection::get_edited_preset_with_vendor_profile() walks the
// "inherits" chain of the edited preset up to the first preset that carries a
// vendor. So a user preset saved from a Cosmyx system preset, which has no
// vendor itself, counts as a Cosmyx machine; a custom printer with no system
// parent, or whose parent is missing, does not. Only the vendor id is
// compared, exactly and case-sensitively: the vendor name is display text and
// another bundle could reuse it.
//
// Header-only, so no upstream source list has to be edited to compile it.
// GUI features read it through src/slic3r/GUI/Cosmyx/CosmyxMachineHook.hpp.
// If the Cosmyx printer bundle is ever renamed, COSMYX_VENDOR_ID and its tests
// in cosmyx-src/machine-detection/tests/ move with it, or every Cosmyx-only
// feature turns off.

#include "libslic3r/Preset.hpp"
#include "libslic3r/PresetBundle.hpp"

namespace Slic3r {
namespace Cosmyx {

// Id of the Cosmyx vendor bundle: the name of its profiles/<id>.json file.
inline constexpr const char* COSMYX_VENDOR_ID = "Cosmyx";

// True when vendor is the Cosmyx bundle. A null vendor is not Cosmyx.
inline bool is_cosmyx_vendor(const VendorProfile* vendor)
{
    return vendor != nullptr && vendor->id == COSMYX_VENDOR_ID;
}

// True when the edited printer preset of bundle, or the first preset of its
// inheritance chain that carries a vendor, belongs to the Cosmyx bundle.
inline bool is_cosmyx_printer(const PresetBundle& bundle)
{
    return is_cosmyx_vendor(bundle.printers.get_edited_preset_with_vendor_profile().vendor);
}

} // namespace Cosmyx
} // namespace Slic3r
