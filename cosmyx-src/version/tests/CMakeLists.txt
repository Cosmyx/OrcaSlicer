# Catch2 tests of the CosmoSlice version (src/slic3r/GUI/Cosmyx/CosmyxVersion.hpp).
# Added to Orca's test build by a single hook line in tests/CMakeLists.txt, in
# their own target so no upstream test source list is edited. The header only
# needs libslic3r (Semver and libslic3r_version.h), not wxWidgets.

add_executable(cosmyx_version_tests
    test_cosmyx_version.cpp
    nanosvg_impl.cpp
)
target_include_directories(cosmyx_version_tests PRIVATE ${CMAKE_SOURCE_DIR}/src)
target_link_libraries(cosmyx_version_tests test_common libslic3r Catch2::Catch2WithMain)
set_property(TARGET cosmyx_version_tests PROPERTY FOLDER "tests")

# The tests link libslic3r, so on Windows the executable needs its DLLs next to
# it before test discovery runs it after the build.
orcaslicer_copy_test_dlls(cosmyx_version_tests)

orcaslicer_discover_tests(cosmyx_version_tests)
