# Catch2 tests of the Cosmyx connection page choice. Added to Orca's test build
# by a single hook line in tests/CMakeLists.txt, in their own target so no
# upstream test source list is edited. The choice is the wxWidgets-free
# src/slic3r/GUI/Cosmyx/ConnectionPage.hpp, so they need neither wxWidgets nor
# libslic3r_gui, and they read no file: the page and the GIF are checked by
# test_connection_page.py, one folder up.

add_executable(cosmyx_connection_gif_tests
    test_connection_page.cpp
)
target_include_directories(cosmyx_connection_gif_tests PRIVATE ${CMAKE_SOURCE_DIR}/src)
target_link_libraries(cosmyx_connection_gif_tests Catch2::Catch2WithMain)
set_property(TARGET cosmyx_connection_gif_tests PROPERTY FOLDER "tests")

orcaslicer_discover_tests(cosmyx_connection_gif_tests)
