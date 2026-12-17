# Catch2 tests of the Cosmyx tool change fan order. Added to Orca's test build
# by a single hook line in tests/CMakeLists.txt, in their own target so no
# upstream test source list is edited. They slice through libslic3r with the
# fff_print test helpers, compiled in here from tests/fff_print/.

add_executable(cosmyx_tool_change_fan_tests
    test_tool_change_fan_order.cpp
    ${CMAKE_SOURCE_DIR}/tests/fff_print/test_helpers.cpp
    nanosvg_impl.cpp
)
target_include_directories(cosmyx_tool_change_fan_tests PRIVATE ${CMAKE_SOURCE_DIR}/src ${CMAKE_SOURCE_DIR}/tests/fff_print)
target_link_libraries(cosmyx_tool_change_fan_tests test_common libslic3r Catch2::Catch2WithMain)
set_property(TARGET cosmyx_tool_change_fan_tests PROPERTY FOLDER "tests")

orcaslicer_copy_test_dlls(cosmyx_tool_change_fan_tests)

# Not orcaslicer_discover_tests(), which takes no TEST_SPEC: only the Cosmyx
# cases, since test_helpers.cpp carries an fff_print scenario fff_print_tests
# already registers.
catch_discover_tests(cosmyx_tool_change_fan_tests TEST_SPEC "[cosmyx]" ADD_TAGS_AS_LABELS)
