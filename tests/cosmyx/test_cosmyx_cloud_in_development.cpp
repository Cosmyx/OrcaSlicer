// Checks of the switch that replaces the cloud login with a "feature in
// development" message (decision 0229), and of the login side panel kept
// hidden while the cloud is in development (decision 0240).

#include <catch2/catch_test_macros.hpp>

#include "libslic3r/AppConfig.hpp"
#include "slic3r/GUI/Cosmyx/logic/CloudInDevelopment.hpp"

using namespace Slic3r::GUI;

TEST_CASE("The cloud login is not offered yet", "[cosmyx]")
{
    CHECK_FALSE(Cosmyx::cloud_login_available);
    CHECK(Cosmyx::cloud_login_in_development());
}

TEST_CASE("The in-development message follows the login switch", "[cosmyx]")
{
    CHECK(Cosmyx::cloud_login_in_development(false));
    CHECK_FALSE(Cosmyx::cloud_login_in_development(true));
}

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
