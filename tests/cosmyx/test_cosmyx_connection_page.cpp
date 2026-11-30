// Checks of the Cosmyx connection page choice (decision 0228): a Cosmyx
// machine without a connection gets the Cosmyx copy of Orca's "missing
// connection" page, every other printer keeps Orca's page.
//
// Only resources/cosmyx is read here: the flatpak test asset drops
// resources/web (decision 0005). The checks against Orca's page (same
// translated strings, every linked file present) are in
// scripts/cosmyx/tests/test_connection_page.py.

#include <catch2/catch_test_macros.hpp>

#include <string>

#include <boost/filesystem/operations.hpp>
#include <boost/filesystem/path.hpp>

#include "slic3r/GUI/Cosmyx/logic/ConnectionPage.hpp"

namespace fs = boost::filesystem;
using namespace Slic3r::GUI::Cosmyx;

namespace {

// The source resources folder, parent of the shipped profiles.
fs::path resources() { return fs::path(PROFILES_DIR).parent_path(); }

} // namespace

TEST_CASE("A printer that is not a Cosmyx machine keeps Orca's page", "[cosmyx][ConnectionPage]")
{
    CHECK(std::string(connection_page(false)) == "web/orca/missing_connection.html");
    CHECK(std::string(connection_page(false)) == ORCA_CONNECTION_PAGE);
}

TEST_CASE("A Cosmyx machine gets the Cosmyx page", "[cosmyx][ConnectionPage]")
{
    CHECK(std::string(connection_page(true)) == "cosmyx/web/missing_connection.html");
    CHECK(std::string(connection_page(true)) == COSMYX_CONNECTION_PAGE);
}

TEST_CASE("The Cosmyx page and its GIF ship in the resources", "[cosmyx][ConnectionPage]")
{
    const fs::path page = resources() / COSMYX_CONNECTION_PAGE;
    CHECK(fs::is_regular_file(page));
    CHECK(fs::is_regular_file(page.parent_path() / "setup_connection.gif"));
}
