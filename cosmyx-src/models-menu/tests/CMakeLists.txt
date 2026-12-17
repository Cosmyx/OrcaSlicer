# Catch2 tests of the Cosmyx 3D models menu. Added to Orca's test build by a
# single hook line in tests/CMakeLists.txt, in their own target so no upstream
# test source list is edited. They read the wxWidgets-free, header-only
# catalogue and slot logic from src/slic3r/GUI/Cosmyx/ and link libslic3r only,
# so they need neither wxWidgets nor libslic3r_gui. The shipped models and the
# calibration preset are read from resources/cosmyx/ (PROFILES_DIR is
# <source>/resources/profiles).

add_executable(cosmyx_models_menu_tests
    test_cosmyx_models.cpp
    test_menu_slot.cpp
    nanosvg_impl.cpp
)
target_include_directories(cosmyx_models_menu_tests PRIVATE ${CMAKE_SOURCE_DIR}/src)
target_link_libraries(cosmyx_models_menu_tests test_common libslic3r Catch2::Catch2WithMain)
set_property(TARGET cosmyx_models_menu_tests PROPERTY FOLDER "tests")

# Model::read_from_file() pulls in the STEP reader, so on Windows the executable
# needs the OCCT DLLs next to it before test discovery runs it after the build.
orcaslicer_copy_test_dlls(cosmyx_models_menu_tests)

orcaslicer_discover_tests(cosmyx_models_menu_tests)
