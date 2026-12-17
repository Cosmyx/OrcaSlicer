// Range check of filament_ironing_temperature. DynamicPrintConfig::validate(), which the GUI
// and the CLI run before slicing, copies the config into a static FullPrintConfig and only
// checks its keys; the option is not one of them, so without the Cosmyx hook in validate()
// a profile, 3MF project or CLI config holding 600 validates cleanly and the G-code then
// sets the nozzle to M104 S600 while ironing.

#include <catch2/catch_test_macros.hpp>

#include <map>
#include <string>

#include "libslic3r/Config.hpp"
#include "libslic3r/Cosmyx/IroningTemperature.hpp"
#include "libslic3r/PrintConfig.hpp"

using namespace Slic3r;

namespace {

const std::string key = Cosmyx::ironing_temperature_key;

} // namespace

TEST_CASE("Config validation refuses an ironing temperature above its maximum", "[cosmyx][IroningTemperature]")
{
    const ConfigOptionDef* def = print_config_def.get(key);
    REQUIRE(def != nullptr);
    REQUIRE(int(def->max) == 500);

    DynamicPrintConfig config = DynamicPrintConfig::full_print_config();
    config.set_deserialize_strict(key, "600");
    const std::map<std::string, std::string> errors = config.validate();
    REQUIRE(errors.count(key) == 1);
    CHECK(errors.at(key) == "600 not in range [0, 500]");
}

TEST_CASE("Config validation refuses a negative ironing temperature", "[cosmyx][IroningTemperature]")
{
    DynamicPrintConfig config = DynamicPrintConfig::full_print_config();
    config.set_deserialize_strict(key, "0,-5");
    const std::map<std::string, std::string> errors = config.validate();
    CHECK(errors.count(key) == 1);
}

TEST_CASE("Config validation accepts ironing temperatures inside the range", "[cosmyx][IroningTemperature]")
{
    // Guards the two tests above: the bounds themselves stay valid.
    DynamicPrintConfig config = DynamicPrintConfig::full_print_config();
    config.set_deserialize_strict(key, "0,500");
    const std::map<std::string, std::string> errors = config.validate();
    CHECK(errors.count(key) == 0);
}

TEST_CASE("The range check keeps an error already found for the option", "[cosmyx][IroningTemperature]")
{
    DynamicPrintConfig config = DynamicPrintConfig::full_print_config();
    config.set_deserialize_strict(key, "600");
    const std::map<std::string, std::string> errors = Cosmyx::validate_ironing_temperature(config, {{key, "earlier"}});
    REQUIRE(errors.count(key) == 1);
    CHECK(errors.at(key) == "earlier");
}
