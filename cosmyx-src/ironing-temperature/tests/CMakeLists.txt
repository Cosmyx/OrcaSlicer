# Catch2 tests of the Cosmyx per-filament ironing temperature. Added to Orca's test build by
# a single hook line in tests/CMakeLists.txt, in their own target so no upstream test source
# list is edited. They slice with the fff_print helpers, whose source is compiled in here.

add_executable(cosmyx_ironing_temperature_tests
    test_ironing_temperature.cpp
    test_ironing_temperature_validation.cpp
    ${CMAKE_SOURCE_DIR}/tests/fff_print/test_helpers.cpp
    nanosvg_impl.cpp
)
target_include_directories(cosmyx_ironing_temperature_tests PRIVATE ${CMAKE_SOURCE_DIR}/src ${CMAKE_SOURCE_DIR}/tests/fff_print)
target_link_libraries(cosmyx_ironing_temperature_tests test_common libslic3r Catch2::Catch2WithMain)
set_property(TARGET cosmyx_ironing_temperature_tests PROPERTY FOLDER "tests")

orcaslicer_copy_test_dlls(cosmyx_ironing_temperature_tests)

# Not orcaslicer_discover_tests(), which takes no TEST_SPEC: only the Cosmyx cases, since
# test_helpers.cpp carries an fff_print scenario fff_print_tests already registers.
catch_discover_tests(cosmyx_ironing_temperature_tests TEST_SPEC "[cosmyx]" ADD_TAGS_AS_LABELS)
