# Cosmyx UI languages (DECISION.md). Included once from src/slic3r/CMakeLists.txt,
# right after libslic3r_gui is created, through a single hook line, so the
# feature's sources join the GUI library without an edit to upstream's source
# list.
#
# The cosmyx-src folder is added to the library's include path, so the hook
# lines in Preferences.cpp and GUI_App.cpp include
# "languages-offer/Languages.hpp". Removing the feature means deleting this
# folder and the hook lines that name it.

target_sources(libslic3r_gui PRIVATE
    ${CMAKE_CURRENT_LIST_DIR}/Languages.cpp
    ${CMAKE_CURRENT_LIST_DIR}/Languages.hpp
    ${CMAKE_CURRENT_LIST_DIR}/UiLocaleTable.inc
    ${CMAKE_CURRENT_LIST_DIR}/UiLocales.cpp
    ${CMAKE_CURRENT_LIST_DIR}/UiLocales.hpp
)
target_include_directories(libslic3r_gui PRIVATE ${CMAKE_SOURCE_DIR}/cosmyx-src)
