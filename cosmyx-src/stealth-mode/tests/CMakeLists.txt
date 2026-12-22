# Catch2 tests of the forced stealth mode. Added to Orca's test build by a
# single hook line at the end of tests/CMakeLists.txt, in their own target so
# no upstream test source list is edited. They link libslic3r for
# AppConfig::get_stealth_mode() and read the header-only guide policy from
# src/slic3r/GUI/Cosmyx/, so they need neither wxWidgets nor libslic3r_gui.

add_executable(cosmyx_stealth_mode_tests
    test_stealth_mode.cpp
    nanosvg_impl.cpp
)
target_include_directories(cosmyx_stealth_mode_tests PRIVATE ${CMAKE_SOURCE_DIR}/src)
target_link_libraries(cosmyx_stealth_mode_tests test_common libslic3r Catch2::Catch2WithMain)
set_property(TARGET cosmyx_stealth_mode_tests PROPERTY FOLDER "tests")

# The tests link libslic3r, so on Windows the executable needs its DLLs next to
# it before test discovery runs it after the build.
orcaslicer_copy_test_dlls(cosmyx_stealth_mode_tests)

orcaslicer_discover_tests(cosmyx_stealth_mode_tests)
