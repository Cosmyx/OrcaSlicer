// Checks of the CosmoSlice version helpers (src/slic3r/GUI/Cosmyx/CosmyxVersion.hpp):
// the version the app shows, the order of the skipped version and the version
// read from a release tag.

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
}

TEST_CASE("The app version is Orca's version followed by the Cosmyx patch", "[cosmyx][version]")
{
    const std::string version = CosmyxVersion::app_version();
    REQUIRE(Semver::parse(version).has_value());
#ifdef COSMYX_VERSION
    const std::string orca  = SoftFever_VERSION;
    const std::string::size_type dash = orca.find_first_of("-+");
    const std::string numbers = orca.substr(0, dash);
    CHECK(version.rfind(numbers + ".", 0) == 0);
    CHECK(version != orca);
    CHECK(CosmyxVersion::is_newer(version, orca));
#else
    CHECK(version == SoftFever_VERSION);
#endif
}

TEST_CASE("is_newer orders CosmoSlice versions by number", "[cosmyx][version]")
{
    CHECK(CosmyxVersion::is_newer("2.5.3.10", "2.5.3.9"));
    CHECK_FALSE(CosmyxVersion::is_newer("2.5.3.9", "2.5.3.10"));
    CHECK(CosmyxVersion::is_newer("2.5.3.9", "2.5.3.8"));
    CHECK_FALSE(CosmyxVersion::is_newer("2.5.3.8", "2.5.3.8"));
    CHECK(CosmyxVersion::is_newer("2.5.4.8", "2.5.3.99"));
    CHECK(CosmyxVersion::is_newer("2.6.0.8", "2.5.3.12"));
    CHECK(CosmyxVersion::is_newer("2.6.0.10", "2.6.0.9"));
    CHECK(CosmyxVersion::is_newer("2.5.3.8", "2.5.3.8-dev"));
}

TEST_CASE("is_newer reads skipped versions stored by older builds", "[cosmyx][version]")
{
    CHECK(CosmyxVersion::is_newer("2.5.3.8", "2.5.3"));
    CHECK(CosmyxVersion::is_newer("2.5.3.9", "2.5.308"));
    CHECK_FALSE(CosmyxVersion::is_newer("2.5.3.8", "2.6.0"));
}

TEST_CASE("is_newer never hides a version behind an unreadable one", "[cosmyx][version]")
{
    CHECK(CosmyxVersion::is_newer("2.5.3.8", "garbage"));
    CHECK_FALSE(CosmyxVersion::is_newer("garbage", "2.5.3.8"));
}

TEST_CASE("release_version gives the tag as written", "[cosmyx][version]")
{
    const std::string base = "https://github.com/Cosmyx/OrcaSlicer/releases/tag/";
    CHECK(CosmyxVersion::release_version(base + "v2.5.3.8", parsed("2.5.3.8")) == "2.5.3.8");
    CHECK(CosmyxVersion::release_version(base + "v2.5.3.10", parsed("2.5.3.10")) == "2.5.3.10");
    // Semver reads 2.6.0.9 as 2.6.9: only the tag tells them apart.
    CHECK(CosmyxVersion::release_version(base + "v2.6.0.9", parsed("2.6.0.9")) == "2.6.0.9");
    CHECK(CosmyxVersion::release_version(base + "2.5.3.8-beta", parsed("2.5.3.8-beta")) == "2.5.3.8-beta");
}

TEST_CASE("release_version falls back to Semver's text", "[cosmyx][version]")
{
    CHECK(CosmyxVersion::release_version("", parsed("2.5.3")) == "2.5.3");
    CHECK(CosmyxVersion::release_version("https://example.invalid/download", parsed("2.5.3")) == "2.5.3");
    // A tag that is not the chosen version is not shown.
    CHECK(CosmyxVersion::release_version("https://github.com/Cosmyx/OrcaSlicer/releases/tag/v9.9.9.9", parsed("2.5.3")) == "2.5.3");
}
