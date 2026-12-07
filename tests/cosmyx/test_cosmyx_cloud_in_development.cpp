// Checks of the switch that replaces the cloud login with a "feature in
// development" message (decision 0229).

#include <catch2/catch_test_macros.hpp>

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
