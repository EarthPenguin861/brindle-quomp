# Launcher/tvos/build-tvos.command passes these explicitly, including on incremental builds.
option(MKW_TVOS_THIN_LTO "Optimize tvOS game and runtime across files with ThinLTO" OFF)
set(MKW_TVOS_PGO "" CACHE STRING "Empty (off), generate, or an absolute .profdata path")
message(STATUS "tvOS ${MKW_TVOS_CPU}: translated ${MKW_TRANSLATED_OPT} ${MKW_TRANSLATED_SLP_OPTION}, ThinLTO=${MKW_TVOS_THIN_LTO}, PGO='${MKW_TVOS_PGO}'")

set(_game_compile)
set(_game_link)
if(MKW_TVOS_PGO STREQUAL "generate")
    list(APPEND _game_compile -fprofile-instr-generate)
    list(APPEND _game_link -fprofile-instr-generate)
    set_property(SOURCE "${MKW_RUNTIME_SOURCE_DIR}/src/platform/tvos/tvos_app.cpp"
        APPEND PROPERTY COMPILE_DEFINITIONS MKW_PGO_GENERATE=1)
elseif(NOT MKW_TVOS_PGO STREQUAL "")
    if(NOT IS_ABSOLUTE "${MKW_TVOS_PGO}" OR NOT EXISTS "${MKW_TVOS_PGO}" OR IS_DIRECTORY "${MKW_TVOS_PGO}")
        message(FATAL_ERROR "MKW_TVOS_PGO must be generate, empty or an absolute profile file: ${MKW_TVOS_PGO}")
    endif()
    # Invalidate objects and PCHs when the profile is replaced at the same path.
    set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${MKW_TVOS_PGO}")
    file(SHA256 "${MKW_TVOS_PGO}" _profile_hash)
    list(APPEND _game_compile "-fprofile-instr-use=${MKW_TVOS_PGO}" "-DMKW_PGO_PROFILE_HASH=h${_profile_hash}")
endif()

if(MKW_TVOS_THIN_LTO)
    list(APPEND _game_compile -flto=thin)
    list(APPEND _game_link -flto=thin)
    # The link optimizer has its own vectorizer settings. Keep the SLP experiment separate.
    if(NOT MKW_TVOS_TRANSLATED_SLP)
        list(APPEND _game_link "LINKER:-mllvm,-vectorize-slp=false")
    endif()
endif()

# Include dispatch/registration and the common runtime, excluding assembly, SDL, Aurora and Dawn.
foreach(target IN LISTS MKW_ALL_BUILD_TARGETS)
    if(TARGET ${target})
        if(_game_compile)
            target_compile_options(${target} PRIVATE "$<$<COMPILE_LANGUAGE:CXX>:${_game_compile}>")
        endif()
        if(_game_link AND target MATCHES "^(WiiCompiled|RetroRewind)$")
            target_link_options(${target} PRIVATE ${_game_link})
        endif()
    endif()
endforeach()
