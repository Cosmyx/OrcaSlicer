# Catch2 test of the temporary cloud in development feature. Added to Orca's
# test build by a single hook line in tests/CMakeLists.txt, in its own target so
# no upstream test source list is edited. It links libslic3r only: the GUI part
# of the feature needs wxWidgets and the application, and is pinned by the
# Python hook tests instead.

add_executable(cosmyx_cloud_in_development_tests
    test_login_side_panel.cpp
    nanosvg_impl.cpp
)
target_include_directories(cosmyx_cloud_in_development_tests PRIVATE ${CMAKE_SOURCE_DIR}/src)
target_link_libraries(cosmyx_cloud_in_development_tests test_common libslic3r Catch2::Catch2WithMain)
set_property(TARGET cosmyx_cloud_in_development_tests PROPERTY FOLDER "tests")

# The tests link libslic3r, so on Windows the executable needs its DLLs next to
# it before test discovery runs it after the build.
orcaslicer_copy_test_dlls(cosmyx_cloud_in_development_tests)

orcaslicer_discover_tests(cosmyx_cloud_in_development_tests)
