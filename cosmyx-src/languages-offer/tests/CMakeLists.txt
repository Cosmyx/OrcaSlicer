# Catch2 tests of the wxWidgets-free UI language rules (DECISION.md). Added to
# Orca's test build by a single hook line in tests/CMakeLists.txt. They build
# UiLocales.cpp on its own, so they link neither wxWidgets nor libslic3r_gui.

add_executable(cosmyx_languages_offer_tests
    test_ui_locales.cpp
    test_ui_locale_selector.cpp
    ${CMAKE_CURRENT_SOURCE_DIR}/../UiLocales.cpp
)
target_include_directories(cosmyx_languages_offer_tests PRIVATE ${CMAKE_SOURCE_DIR}/cosmyx-src)
target_link_libraries(cosmyx_languages_offer_tests test_common Catch2::Catch2WithMain)
set_property(TARGET cosmyx_languages_offer_tests PROPERTY FOLDER "tests")

orcaslicer_discover_tests(cosmyx_languages_offer_tests)
