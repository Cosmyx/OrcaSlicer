// The home page login side panel stays hidden while the cloud is in
// development, whatever the stored preference says.

#include <catch2/catch_test_macros.hpp>

#include "libslic3r/AppConfig.hpp"

TEST_CASE("The login side panel stays hidden", "[cosmyx]")
{
    Slic3r::AppConfig config;

    SECTION("stored as shown") {
        config.set_bool("hide_login_side_panel", false);
        CHECK(config.get_hide_login_side_panel());
    }
    SECTION("stored as hidden") {
        config.set_bool("hide_login_side_panel", true);
        CHECK(config.get_hide_login_side_panel());
    }
}
