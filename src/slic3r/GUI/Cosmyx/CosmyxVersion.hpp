#pragma once

// CosmoSlice version, written like the release tag: Orca's version followed by
// the Cosmyx patch number, e.g. "2.5.3.8" for tag v2.5.3.8.
//
// The build step cosmyx-src/version/set_cosmyx_version.py defines
// COSMYX_VERSION in libslic3r_version.h and leaves SoftFever_VERSION at Orca's
// version, because SoftFever_VERSION is written into 3MF, preset and project
// files that OrcaSlicer reads back: Orca's semver reads a fourth part into the
// patch (2.5.3.8 as 2.5.308), so OrcaSlicer 2.5.x would call such a file
// newer. Only what the user sees and the update check go through this header,
// from one-line hooks marked Cosmyx. Without the step (a plain upstream
// build), COSMYX_VERSION is not defined and Orca's version is used.
//
// The update check compares versions with Orca's Semver as upstream does. For
// x.y.z.p it ranks by z*100+p, which orders CosmoSlice tags correctly while the
// patch stays below 100 (the build step enforces it).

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
// ("2.5.3.10" sorted before "2.5.3.9"). A reference that cannot be read never
// hides a version; a candidate that cannot be read is never newer.
inline bool is_newer(const std::string &candidate, const std::string &reference)
{
    const boost::optional<Semver> newer = Semver::parse(candidate);
    if (!newer)
        return false;
    const boost::optional<Semver> older = Semver::parse(reference);
    return !older || *newer > *older;
}

// The version of a GitHub release as its tag writes it, from the release page
// URL (".../releases/tag/v2.5.3.8" gives "2.5.3.8"). Semver cannot give it
// back: 2.6.0.9 is read as 2.6.9. Falls back to Semver's text when the URL
// carries no tag or its tag is not that version.
inline std::string release_version(const std::string &html_url, const Semver &version)
{
    static const std::string marker = "/releases/tag/";
    const std::string::size_type pos = html_url.rfind(marker);
    if (pos != std::string::npos) {
        std::string tag = html_url.substr(pos + marker.size());
        if (!tag.empty() && (tag.front() == 'v' || tag.front() == 'V'))
            tag.erase(0, 1);
        const boost::optional<Semver> parsed = Semver::parse(tag);
        if (parsed && *parsed == version)
            return tag;
    }
    return version.to_string_sf();
}

} // namespace CosmyxVersion
} // namespace GUI
} // namespace Slic3r
