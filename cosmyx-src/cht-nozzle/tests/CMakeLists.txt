# Catch2 tests of the CHT nozzle type. Added to Orca's test build by a single
# hook line in tests/CMakeLists.txt. They link libslic3r, where the hooks live.

add_executable(cosmyx_cht_nozzle_tests
    test_cht_nozzle.cpp
    nanosvg_impl.cpp
)
target_link_libraries(cosmyx_cht_nozzle_tests test_common libslic3r nlohmann_json Catch2::Catch2WithMain)
# deps_src puts <nlohmann/json.hpp> on the include path the way libslic3r resolves it.
target_include_directories(cosmyx_cht_nozzle_tests PRIVATE ${CMAKE_SOURCE_DIR}/src ${CMAKE_SOURCE_DIR}/deps_src)
set_property(TARGET cosmyx_cht_nozzle_tests PROPERTY FOLDER "tests")

orcaslicer_copy_test_dlls(cosmyx_cht_nozzle_tests)

orcaslicer_discover_tests(cosmyx_cht_nozzle_tests)
