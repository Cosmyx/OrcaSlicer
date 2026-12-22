#pragma once

// CosmoSlice version, written like the release tag: Orca's version, a dash and
// the Cosmyx patch number, e.g. "2.5.3-8" for tag v2.5.3-8.
//
// The build step cosmyx-src/version/set_cosmyx_version.py defines
// COSMYX_VERSION in libslic3r_version.h and leaves SoftFever_VERSION at Orca's
// version, because SoftFever_VERSION is written into 3MF, preset and project
// files and compared when they are read back: 2.5.3-8 ranks before 2.5.3, so
// CosmoSlice would call the files of its own OrcaSlicer base newer. Only what
// the user sees and the update check go through this header, from one-line
// hooks marked Cosmyx. Without the step (a plain upstream build),
// COSMYX_VERSION is not defined and Orca's version is used.
//
// The update check compares versions with Orca's Semver, unchanged: it orders
// the number after the dash by value.

#include <string>

#include "libslic3r/Semver.hpp"
#include "libslic3r_version.h"

namespace Slic3r {
namespace GUI {
// Not Slic3r::GUI::Cosmyx: the languages feature checks that "Cosmyx::" in
// GUI_App.cpp names only its own hook.
namespace CosmyxVersion {

// The version shown to the user and compared by the update check.
inline std::string app_version()
{
#ifdef COSMYX_VERSION
    return COSMYX_VERSION;
#else
    return SoftFever_VERSION;
#endif
}

// True when candidate is a newer version than reference, in the update check's
// order. Used for the skipped version, which upstream compared as text
// ("2.5.3-10" sorted before "2.5.3-9"). A reference that cannot be read never
// hides a version; a candidate that cannot be read is never newer.
inline bool is_newer(const std::string &candidate, const std::string &reference)
{
    const boost::optional<Semver> newer = Semver::parse(candidate);
    if (!newer)
        return false;
    const boost::optional<Semver> older = Semver::parse(reference);
    return !older || *newer > *older;
}

} // namespace CosmyxVersion
} // namespace GUI
} // namespace Slic3r
