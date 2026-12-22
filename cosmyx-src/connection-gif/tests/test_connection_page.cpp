// Checks of the Cosmyx connection page choice
// (src/slic3r/GUI/Cosmyx/ConnectionPage.hpp): a Cosmyx machine without a
// connection gets the Cosmyx copy of Orca's "missing connection" page, every
// other printer keeps Orca's page.
//
// No file is read here: the page, its GIF and its links to Orca's files are
// checked by cosmyx-src/connection-gif/test_connection_page.py.

#include <catch2/catch_test_macros.hpp>

#include <string>

#include "slic3r/GUI/Cosmyx/ConnectionPage.hpp"

using namespace Slic3r::GUI::Cosmyx;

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

TEST_CASE("The Cosmyx page sits apart from Orca's page", "[cosmyx][ConnectionPage]")
{
    // A shared path would make the swap a no-op or overwrite Orca's page.
    CHECK(std::string(ORCA_CONNECTION_PAGE) != COSMYX_CONNECTION_PAGE);
    CHECK(std::string(COSMYX_CONNECTION_PAGE).rfind("cosmyx/", 0) == 0);
}

// The choice is a constant expression, so it costs nothing in load_url().
static_assert(connection_page(false) == ORCA_CONNECTION_PAGE, "Orca's page for any other printer");
static_assert(connection_page(true) == COSMYX_CONNECTION_PAGE, "Cosmyx page for a Cosmyx machine");
