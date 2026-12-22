// Checks of the CHT nozzle type added by the "// Cosmyx" hooks in
// CommonDefs.hpp, PrintConfig.hpp, PrintConfig.cpp, Print.cpp and
// resources/info/nozzle_info.json.
//
// Why ntCHT sits between ntBrass and ntE3D: the GUI stores the selected
// position of a coEnums combo box as the enum value (Field.cpp, Choice), so the
// index of "cht" in nozzle_type's enum_values must equal int(ntCHT). Upstream
// lists five choices (undefine..brass, values 0..4) and keeps ntE3D (value 5)
// out of them, so the plain push_back of "cht" lands at index 5 only if ntCHT
// takes value 5 and ntE3D moves to 6. ntE3D's number is never saved: configs,
// profiles and 3MF files store the key string, and ntE3D is not in the keys map.

#include <catch2/catch_test_macros.hpp>

#include <algorithm>
#include <cstddef>
#include <iterator>
#include <string>
#include <vector>

#include <boost/filesystem/path.hpp>
#include <boost/nowide/fstream.hpp>

#include <nlohmann/json.hpp>

#include "libslic3r/CommonDefs.hpp"
#include "libslic3r/Config.hpp"
#include "libslic3r/Print.hpp"
#include "libslic3r/PrintConfig.hpp"
#include "libslic3r/Utils.hpp"

using namespace Slic3r;

namespace {

// Folder that holds info/nozzle_info.json: the parent of resources/profiles.
std::string resources_folder()
{
    return boost::filesystem::path(std::string(PROFILES_DIR)).parent_path().string();
}

std::ptrdiff_t index_of(const std::vector<std::string>& values, const std::string& value)
{
    const auto it = std::find(values.begin(), values.end(), value);
    return it == values.end() ? -1 : std::distance(values.begin(), it);
}

} // namespace

TEST_CASE("CHT sits at the index of its enum value in nozzle_type", "[cosmyx][ChtNozzle]")
{
    const ConfigOptionDef* opt = print_config_def.get("nozzle_type");
    REQUIRE(opt != nullptr);
    REQUIRE(opt->enum_values.size() == opt->enum_labels.size());

    const std::ptrdiff_t index = index_of(opt->enum_values, "cht");
    REQUIRE(index >= 0);
    CHECK(index == std::ptrdiff_t(int(ntCHT)));
    CHECK(opt->enum_labels[std::size_t(index)] == "CHT");
    CHECK(int(ntCHT) < int(ntE3D));
    CHECK(int(ntE3D) < int(ntCount));

    // Every choice keeps the enum value of its index, upstream ones included.
    REQUIRE(opt->enum_keys_map != nullptr);
    for (std::size_t i = 0; i < opt->enum_values.size(); ++i) {
        INFO("choice " << opt->enum_values[i]);
        CHECK(opt->enum_keys_map->at(opt->enum_values[i]) == int(i));
    }
    for (const char* key : {"undefine", "hardened_steel", "stainless_steel", "tungsten_carbide", "brass"})
        CHECK(index_of(opt->enum_values, key) >= 0);
}

TEST_CASE("CHT enum and string maps round-trip", "[cosmyx][ChtNozzle]")
{
    CHECK(NozzleTypeEumnToStr.at(ntCHT) == "cht");
    CHECK(NozzleTypeStrToEumn.at("cht") == ntCHT);
    for (const auto& [type, name] : NozzleTypeEumnToStr) {
        INFO("nozzle type " << name);
        CHECK(NozzleTypeStrToEumn.at(name) == type);
    }

    CHECK(ConfigOptionEnum<NozzleType>::get_enum_values().at("cht") == int(ntCHT));
    CHECK(ConfigOptionEnum<NozzleType>::get_enum_names().at(std::size_t(int(ntCHT))) == "cht");
}

TEST_CASE("A nozzle_type of cht loads and saves, scalar and per extruder", "[cosmyx][ChtNozzle]")
{
    DynamicPrintConfig config;
    config.set_deserialize_strict("nozzle_type", "cht");
    const auto* opt = config.option<ConfigOptionEnumsGenericNullable>("nozzle_type");
    REQUIRE(opt != nullptr);
    CHECK(opt->values == std::vector<int>{int(ntCHT)});
    CHECK(opt->serialize() == "cht");

    config.set_deserialize_strict("nozzle_type", "cht,tungsten_carbide");
    opt = config.option<ConfigOptionEnumsGenericNullable>("nozzle_type");
    REQUIRE(opt != nullptr);
    CHECK(opt->values == std::vector<int>{int(ntCHT), int(ntTungstenCarbide)});
    CHECK(opt->serialize() == "cht,tungsten_carbide");

    // A standalone option built from the definition reads the same keys.
    ConfigOptionEnumsGeneric generic(print_config_def.get("nozzle_type")->enum_keys_map);
    CHECK(generic.deserialize("hardened_steel,cht"));
    CHECK(generic.values == std::vector<int>{int(ntHardenedSteel), int(ntCHT)});
    CHECK(generic.serialize() == "hardened_steel,cht");
}

TEST_CASE("nozzle_info.json gives CHT a hardness of 65", "[cosmyx][ChtNozzle]")
{
    const boost::filesystem::path file = boost::filesystem::path(resources_folder()) / "info" / "nozzle_info.json";
    boost::nowide::ifstream in(file.string());
    REQUIRE(in.good());
    const nlohmann::json j = nlohmann::json::parse(in);
    CHECK(j["nozzle_hrc"]["cht"].get<int>() == 65);
    CHECK(j["nozzle_hrc"]["tungsten_carbide"].get<int>() == 85);
}

TEST_CASE("Print reports the CHT hardness", "[cosmyx][ChtNozzle]")
{
    // get_hrc_by_nozzle_type() reads nozzle_info.json from resources_dir() on
    // its first call and caches it, so the real folder is set before that call.
    const std::string previous = resources_dir();
    set_resources_dir(resources_folder());
    CHECK(Print::get_hrc_by_nozzle_type(ntCHT) == 65);
    CHECK(Print::get_hrc_by_nozzle_type(ntTungstenCarbide) == 85);
    CHECK(Print::get_hrc_by_nozzle_type(ntHardenedSteel) == 55);
    set_resources_dir(previous);
}
