// Checks of the CosmoSlice version helpers (src/slic3r/GUI/Cosmyx/CosmyxVersion.hpp):
// the version the app shows, how a release tag is read and shown, and the order
// of the skipped version.

#include <catch2/catch_test_macros.hpp>

#include <string>

#include "libslic3r/Semver.hpp"
#include "libslic3r_version.h"
#include "slic3r/GUI/Cosmyx/CosmyxVersion.hpp"

using namespace Slic3r;
using namespace Slic3r::GUI;

namespace {
Semver parsed(const std::string &text) { return *Semver::parse(text); }
} // namespace

TEST_CASE("SoftFever_VERSION stays Orca's three-number version", "[cosmyx][version]")
{
    // 3MF, presets and projects carry it, and OrcaSlicer reads it back.
    const std::string orca = SoftFever_VERSION;
    REQUIRE(Semver::parse(orca).has_value());
    CHECK(parsed(orca).patch() < 100);
#ifdef COSMYX_VERSION
    CHECK(orca != COSMYX_VERSION);
#endif
}

TEST_CASE("The app version is Orca's version followed by the Cosmyx patch", "[cosmyx][version]")
{
    const std::string version = CosmyxVersion::app_version();
    REQUIRE(Semver::parse(version).has_value());
#ifdef COSMYX_VERSION
    const std::string orca  = SoftFever_VERSION;
    const std::string::size_type dash = orca.find_first_of("-+");
    const std::string numbers = orca.substr(0, dash);
    REQUIRE(version.rfind(numbers + "-", 0) == 0);
    // The patch number is one numeric identifier, so Semver orders it by number.
    const std::string patch = version.substr(numbers.size() + 1, version.find('+') - numbers.size() - 1);
    CHECK_FALSE(patch.empty());
    CHECK(patch.find_first_not_of("0123456789") == std::string::npos);
    CHECK(parsed(version).patch() == parsed(orca).patch());
#else
    CHECK(version == SoftFever_VERSION);
#endif
}

TEST_CASE("is_newer orders CosmoSlice versions by number", "[cosmyx][version]")
{
    CHECK(CosmyxVersion::is_newer("2.5.3-10", "2.5.3-9"));
    CHECK_FALSE(CosmyxVersion::is_newer("2.5.3-9", "2.5.3-10"));
    CHECK(CosmyxVersion::is_newer("2.5.3-9", "2.5.3-8"));
    CHECK_FALSE(CosmyxVersion::is_newer("2.5.3-8", "2.5.3-8"));
    CHECK(CosmyxVersion::is_newer("2.5.3-100", "2.5.3-99"));
    CHECK(CosmyxVersion::is_newer("2.5.4-1", "2.5.3-99"));
    CHECK(CosmyxVersion::is_newer("2.6.0-8", "2.5.3-12"));
    // Build metadata does not count.
    CHECK_FALSE(CosmyxVersion::is_newer("2.5.3-8", "2.5.3-8+dev"));
}

TEST_CASE("is_newer never hides a version behind an unreadable one", "[cosmyx][version]")
{
    CHECK(CosmyxVersion::is_newer("2.5.3-8", "garbage"));
    CHECK_FALSE(CosmyxVersion::is_newer("garbage", "2.5.3-8"));
}

TEST_CASE("Orca's Semver shows a release tag as written", "[cosmyx][version]")
{
    // The update popup and "Skip this Version" show and store to_string_sf().
    for (const std::string tag : {"2.5.3-8", "2.5.3-10", "2.6.0-9"})
        CHECK(parsed(tag).to_string_sf() == tag);
}
