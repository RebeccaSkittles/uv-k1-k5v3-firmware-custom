cmake_minimum_required(VERSION 3.22)
project(xradio-sim C)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS ON)

get_filename_component(XR_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/.." ABSOLUTE)

find_package(SDL2 REQUIRED)

# The simulator runs the real App/ sources (UI, menus, fonts, settings) on top
# of small host implementations of the MCU drivers. No ARM code is executed.
set(XR_APP_SOURCES
    ${XR_ROOT}/App/app/action.c
    ${XR_ROOT}/App/app/app.c
    ${XR_ROOT}/App/app/chFrScanner.c
    ${XR_ROOT}/App/app/common.c
    ${XR_ROOT}/App/app/dtmf.c
    ${XR_ROOT}/App/app/flashlight.c
    ${XR_ROOT}/App/app/generic.c
    ${XR_ROOT}/App/app/main.c
    ${XR_ROOT}/App/app/menu.c
    ${XR_ROOT}/App/app/scanner.c
    ${XR_ROOT}/App/audio.c
    ${XR_ROOT}/App/bitmaps.c
    ${XR_ROOT}/App/dcs.c
    ${XR_ROOT}/App/font.c
    ${XR_ROOT}/App/frequencies.c
    ${XR_ROOT}/App/functions.c
    ${XR_ROOT}/App/helper/battery.c
    ${XR_ROOT}/App/helper/boot.c
    ${XR_ROOT}/App/misc.c
    ${XR_ROOT}/App/radio.c
    ${XR_ROOT}/App/scheduler.c
    ${XR_ROOT}/App/settings.c
    ${XR_ROOT}/App/ui/battery.c
    ${XR_ROOT}/App/ui/helper.c
    ${XR_ROOT}/App/ui/inputbox.c
    ${XR_ROOT}/App/ui/main.c
    ${XR_ROOT}/App/ui/menu.c
    ${XR_ROOT}/App/ui/scanner.c
    ${XR_ROOT}/App/ui/status.c
    ${XR_ROOT}/App/ui/ui.c
    ${XR_ROOT}/App/ui/welcome.c
    ${XR_ROOT}/App/version.c
    ${XR_ROOT}/App/main.c
    ${XR_ROOT}/App/external/printf/printf.c
)

set(XR_SIM_SOURCES
    ${CMAKE_CURRENT_SOURCE_DIR}/src/sim_main.c
    ${CMAKE_CURRENT_SOURCE_DIR}/src/sim_hal.c
    ${CMAKE_CURRENT_SOURCE_DIR}/src/sim_lcd.c
    ${CMAKE_CURRENT_SOURCE_DIR}/src/sim_render.c
    ${CMAKE_CURRENT_SOURCE_DIR}/src/sim_audio.c
    ${CMAKE_CURRENT_SOURCE_DIR}/src/sim_eeprom.c
    ${CMAKE_CURRENT_SOURCE_DIR}/src/sim_bk4819.c
    ${CMAKE_CURRENT_SOURCE_DIR}/src/sim_stubs.c
)

add_executable(xradio-sim ${XR_APP_SOURCES} ${XR_SIM_SOURCES})

# The firmware assumes the ARM EABI: one-byte enums. Files that include the
# firmware's data structures must match that layout. SDL requires int-sized
# enums, so the SDL front end is compiled separately below.
set_source_files_properties(
    ${XR_APP_SOURCES}
    ${CMAKE_CURRENT_SOURCE_DIR}/src/sim_hal.c
    ${CMAKE_CURRENT_SOURCE_DIR}/src/sim_lcd.c
    ${CMAKE_CURRENT_SOURCE_DIR}/src/sim_eeprom.c
    ${CMAKE_CURRENT_SOURCE_DIR}/src/sim_bk4819.c
    ${CMAKE_CURRENT_SOURCE_DIR}/src/sim_stubs.c
    PROPERTIES COMPILE_OPTIONS "-fshort-enums"
)

target_include_directories(xradio-sim PRIVATE
    ${CMAKE_CURRENT_SOURCE_DIR}/include
    ${XR_ROOT}/App
    ${SDL2_INCLUDE_DIRS}
)

target_compile_definitions(xradio-sim PRIVATE
    ENABLE_FEAT_F4HWN
    ENABLE_FLASHLIGHT
    ALERT_TOT=10
    SQL_TONE=550
    PRINTF_INCLUDE_CONFIG_H
    AUTHOR_STRING_1="XRADIO"
    AUTHOR_STRING_2="XRADIO"
    VERSION_STRING_1="v0.1"
    VERSION_STRING_2="v0.1"
    DISPLAY_VERSION_STRING_2="v0.1"
    EDITION_STRING="SIM"
    AUTHOR_STRING="XRADIO"
    VERSION_STRING="v0.1"
    BUILD_COMMIT="sim"
)

target_compile_options(xradio-sim PRIVATE
    -include ${CMAKE_CURRENT_SOURCE_DIR}/include/driver/gpio.h
    -funsigned-char
    -Wall
    -Wno-unused-parameter
    -Wno-unused-function
    -Wno-unused-variable
    -Wno-missing-braces
)

target_link_directories(xradio-sim PRIVATE ${SDL2_LIBRARY_DIRS})
target_link_libraries(xradio-sim PRIVATE ${SDL2_LIBRARIES})
