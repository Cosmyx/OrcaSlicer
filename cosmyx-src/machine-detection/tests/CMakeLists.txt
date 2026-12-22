# Catch2 tests of the Cosmyx machine detection. Added to Orca's test build by a
# single hook line in tests/CMakeLists.txt, in their own target so no upstream
# test source list is edited. They link libslic3r for the preset bundle walked
# by the header-only detection, and read the header-only flip notifier from
# src/slic3r/GUI/Cosmyx/, so they need neither wxWidgets nor libslic3r_gui.

add_executable(cosmyx_machine_detection_tests
    test_cosmyx_machine.cpp
    test_flip_notifier.cpp
    nanosvg_impl.cpp
)
target_include_directories(cosmyx_machine_detection_tests PRIVATE ${CMAKE_SOURCE_DIR}/src)
target_link_libraries(cosmyx_machine_detection_tests test_common libslic3r Catch2::Catch2WithMain)
set_property(TARGET cosmyx_machine_detection_tests PROPERTY FOLDER "tests")

# The tests link libslic3r, so on Windows the executable needs its DLLs next to
# it before test discovery runs it after the build.
orcaslicer_copy_test_dlls(cosmyx_machine_detection_tests)

orcaslicer_discover_tests(cosmyx_machine_detection_tests)
