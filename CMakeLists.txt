# Copyright (C) 2005-2011 MaNGOS <http://getmangos.com/>
# Copyright (C) 2009-2011 MaNGOSZero <https://github.com/mangos/zero>
#
# This program is free software; you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program; if not, write to the Free Software
# Foundation, Inc., 59 Temple Place, Suite 330, Boston, MA  02111-1307  USA

# CMake policies
cmake_minimum_required(VERSION 3.1...3.20)

# Legacy -DPREFIX collides with CMake's own PREFIX placeholder used by
# CMakeCompilerIdDetection.cmake before project() runs. Save it, then remove
# it from both cache and scope so compiler detection is not corrupted (#529, #534).
if(DEFINED PREFIX)
  set(_MANGOS_LEGACY_PREFIX "${PREFIX}")
  unset(PREFIX CACHE)
  unset(PREFIX)
endif()

project(MaNGOS)

set(CMAKE_CXX_STANDARD 14)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

# Allow `find_package()` to use `<PackageName>_ROOT` variable
if(${CMAKE_VERSION} VERSION_GREATER "3.11")
  cmake_policy(SET CMP0074 NEW)
endif()

include(cmake/common.cmake)
include(cmake/options.cmake)
include(cmake/ConfigureModules.cmake)

# TortoiseWoW's module system: modules/<name>/ with a src/ folder, built into
# mangosd (static) or as shared libraries (dynamic).
set(MODULES "disabled" CACHE STRING "Module build mode: disabled, static, dynamic, or default.")
ConfigureModuleBuildOptions()
include(cmake/platform/detect_platform.cmake)

# Force out-of-source build
string(COMPARE EQUAL "${CMAKE_SOURCE_DIR}" "${CMAKE_BINARY_DIR}" BUILDING_IN_SOURCE)
if(BUILDING_IN_SOURCE)
  message(FATAL_ERROR
    "This project requires an out of source build. Remove the file 'CMakeCache.txt' found in this directory before continuing, create a separate build directory and run 'cmake <srcs> [options]' from there."
  )
endif()

find_package(Git)

# Find out what system we use to include the needed libs
if(WIN32)
  if(PLATFORM MATCHES X86) # 32-bit
    set(DEP_ARCH win32)
    set(DEP_DEBUG_DIR win32_debug)
  else() # 64-bit
    set(DEP_ARCH x64)
    set(DEP_DEBUG_DIR x64_Debug)
  endif()
endif()

# Set up the install-prefix
if(CMAKE_INSTALL_PREFIX STREQUAL "/usr/local")
  get_filename_component(PREFIX_ABSOLUTE "../server" ABSOLUTE)
  set(CMAKE_INSTALL_PREFIX ${PREFIX_ABSOLUTE} CACHE PATH "Install path prefix." FORCE)
endif()

if(_MANGOS_LEGACY_PREFIX)
  message(DEPRECATION "The -DPREFIX option is deprecated; use -DCMAKE_INSTALL_PREFIX=${_MANGOS_LEGACY_PREFIX} instead.")
  set(_MANGOS_INSTALL_PREFIX "${_MANGOS_LEGACY_PREFIX}")
  if(NOT WIN32)
    string(REGEX REPLACE "^~" "$ENV{HOME}" _MANGOS_INSTALL_PREFIX "${_MANGOS_INSTALL_PREFIX}")
  endif()
  get_filename_component(_MANGOS_INSTALL_PREFIX "${_MANGOS_INSTALL_PREFIX}" ABSOLUTE)
  set(CMAKE_INSTALL_PREFIX "${_MANGOS_INSTALL_PREFIX}" CACHE PATH "Install path prefix." FORCE)
else()
  set(CMAKE_INSTALL_PREFIX ${CMAKE_INSTALL_PREFIX} CACHE PATH "Install path prefix.")
endif()

# If win32 put it in the bin dir not lib
if(WIN32)
  set(BIN_DIR ${CMAKE_INSTALL_PREFIX})
  set(CONF_DIR ${CMAKE_INSTALL_PREFIX})
  set(LIBS_DIR ${CMAKE_INSTALL_PREFIX})
else()
  set(BIN_DIR ${CMAKE_INSTALL_PREFIX}/bin)
  set(CONF_DIR ${CMAKE_INSTALL_PREFIX}/etc CACHE PATH "Set custom configuration directory")
  set(LIBS_DIR ${CMAKE_INSTALL_PREFIX}/lib)
endif()

# Set RPATH-handing (CMake parameters)
set(CMAKE_SKIP_BUILD_RPATH OFF)
set(CMAKE_BUILD_WITH_INSTALL_RPATH OFF)
set(CMAKE_INSTALL_RPATH ${LIBS_DIR})
set(CMAKE_INSTALL_RPATH_USE_LINK_PATH ON)

# Find needed packages and if necessary abort if something important is missing

if (ENABLE_MAILSENDER)
  set(REQUIRES_LIBCURL ON)
else()
  set(REQUIRES_LIBCURL OFF)
endif()

# Using the prepackages Windows dependencies from the repo
if(WIN32)
  set(MYSQL_INCLUDE_DIR ${CMAKE_SOURCE_DIR}/dep/windows/include/mysql)
  set(MYSQL_LIBRARY ${CMAKE_SOURCE_DIR}/dep/windows/lib/${DEP_ARCH}_release/libmySQL.lib)
  set(MYSQL_DEBUG_LIBRARY ${CMAKE_SOURCE_DIR}/dep/windows/lib/${DEP_DEBUG_DIR}/libmySQL.lib)
  set(MANGOS_USE_EXTERNAL_OPENSSL OFF)
  if(OPENSSL_ROOT_DIR)
    find_path(_EXT_OPENSSL_INCLUDE_DIR
      NAMES openssl/ssl.h
      PATHS "${OPENSSL_ROOT_DIR}/include"
      NO_DEFAULT_PATH
    )
    find_library(_EXT_OPENSSL_CRYPTO_LIB
      NAMES libcrypto crypto libeay32
      PATHS
        "${OPENSSL_ROOT_DIR}/lib"
        "${OPENSSL_ROOT_DIR}/lib/VC/x64/MD"
        "${OPENSSL_ROOT_DIR}/lib/VC/x86/MD"
        "${OPENSSL_ROOT_DIR}/lib/VC"
      NO_DEFAULT_PATH
    )
    find_library(_EXT_OPENSSL_CRYPTO_DEBUG_LIB
      NAMES libcrypto crypto libeay32
      PATHS
        "${OPENSSL_ROOT_DIR}/debug/lib"
        "${OPENSSL_ROOT_DIR}/lib/VC/x64/MDd"
        "${OPENSSL_ROOT_DIR}/lib/VC/x86/MDd"
        "${OPENSSL_ROOT_DIR}/lib"
        "${OPENSSL_ROOT_DIR}/lib/VC/x64/MD"
        "${OPENSSL_ROOT_DIR}/lib/VC/x86/MD"
        "${OPENSSL_ROOT_DIR}/lib/VC"
      NO_DEFAULT_PATH
    )
    if(NOT _EXT_OPENSSL_INCLUDE_DIR OR NOT _EXT_OPENSSL_CRYPTO_LIB)
      message(FATAL_ERROR
        "OPENSSL_ROOT_DIR was specified ('${OPENSSL_ROOT_DIR}'), "
        "but OpenSSL headers (include/openssl/ssl.h) or crypto import library "
        "(libcrypto.lib / libeay32.lib) could not be found."
      )
    endif()
    if(NOT _EXT_OPENSSL_CRYPTO_DEBUG_LIB)
      set(_EXT_OPENSSL_CRYPTO_DEBUG_LIB "${_EXT_OPENSSL_CRYPTO_LIB}")
    endif()
    # Stage only OpenSSL headers so a shared package root (e.g. vcpkg) cannot
    # shadow bundled static zlib/mysql/boost headers with DLL-import variants.
    set(_EXT_OPENSSL_ISOLATED_INC "${CMAKE_BINARY_DIR}/external_openssl_include")
    file(REMOVE_RECURSE "${_EXT_OPENSSL_ISOLATED_INC}")
    file(MAKE_DIRECTORY "${_EXT_OPENSSL_ISOLATED_INC}")
    file(COPY "${_EXT_OPENSSL_INCLUDE_DIR}/openssl" DESTINATION "${_EXT_OPENSSL_ISOLATED_INC}")
    set(OPENSSL_INCLUDE_DIR "${_EXT_OPENSSL_ISOLATED_INC}")
    set(OPENSSL_LIBRARIES "${_EXT_OPENSSL_CRYPTO_LIB}")
    set(OPENSSL_DEBUG_LIBRARIES "${_EXT_OPENSSL_CRYPTO_DEBUG_LIB}")
    set(MANGOS_USE_EXTERNAL_OPENSSL ON)
    file(GLOB _EXT_OPENSSL_RUNTIME_DLLS_REL
      "${OPENSSL_ROOT_DIR}/bin/libcrypto-*.dll"
      "${OPENSSL_ROOT_DIR}/bin/legacy.dll"
      "${OPENSSL_ROOT_DIR}/bin/libeay32.dll"
    )
    file(GLOB _EXT_OPENSSL_RUNTIME_DLLS_DBG
      "${OPENSSL_ROOT_DIR}/debug/bin/libcrypto-*.dll"
      "${OPENSSL_ROOT_DIR}/debug/bin/legacy.dll"
      "${OPENSSL_ROOT_DIR}/debug/bin/libeay32.dll"
    )
    if(NOT _EXT_OPENSSL_RUNTIME_DLLS_DBG)
      set(_EXT_OPENSSL_RUNTIME_DLLS_DBG ${_EXT_OPENSSL_RUNTIME_DLLS_REL})
    endif()
    message(STATUS "Using external OpenSSL from ${OPENSSL_ROOT_DIR}: ${_EXT_OPENSSL_CRYPTO_LIB}")
  else()
    set(OPENSSL_INCLUDE_DIR ${CMAKE_SOURCE_DIR}/dep/windows/include)
    set(OPENSSL_LIBRARIES ${CMAKE_SOURCE_DIR}/dep/windows/lib/${DEP_ARCH}_release/libeay32.lib)
    set(OPENSSL_DEBUG_LIBRARIES ${CMAKE_SOURCE_DIR}/dep/windows/lib/${DEP_DEBUG_DIR}/libeay32.lib)
  endif()
  set(ZLIB_INCLUDE_DIRS ${CMAKE_SOURCE_DIR}/dep/windows/include/zlib)
  if (REQUIRES_LIBCURL AND MSVC)
    # MinGW falls through to find_package(CURL) below, which picks up
    # libcurl from the toolchain environment (e.g., MSYS2).
    set(CURL_INCLUDE_DIR ${CMAKE_SOURCE_DIR}/dep/windows/optional_dependencies/curl/include)
    set(CURL_LIBRARY     ${CMAKE_SOURCE_DIR}/dep/windows/optional_dependencies/curl/lib/libcurl.lib)
  endif()
endif()

# *nix-specific packages
if(UNIX)
  find_package(MySQL REQUIRED)
  find_package(OpenSSL REQUIRED)
  find_package(ZLIB REQUIRED)
endif()

if(REQUIRES_LIBCURL)
  if(WIN32)
    find_package(CURL) # No `REQUIRED`, since we want to print our own message.
    if(NOT CURL_FOUND OR NOT CURL_VERSION_STRING)
      message(FATAL_ERROR
              "Your build options require CURL to be present, but it was not found.\n"
              "You can find a script to automatically download CURL in dep/windows/optional_dependencies"
      )
    endif()
  else()
    find_package(CURL REQUIRED)
  endif()
endif()

# Add uninstall script and target
#configure_file(
#  "${CMAKE_CURRENT_SOURCE_DIR}/cmake/cmake_uninstall.cmake.in"
#  "${CMAKE_CURRENT_BINARY_DIR}/cmake_uninstall.cmake"
#  IMMEDIATE @ONLY
#)

#add_custom_target(uninstall
#  "${CMAKE_COMMAND}" -P "${CMAKE_CURRENT_BINARY_DIR}/cmake_uninstall.cmake"
#)

# Find core revision
if(NOT GIT_EXECUTABLE)
  set(rev_date "1970-01-01 00:00:00 +0000")
  set(rev_hash "unknown")
else()
  execute_process(
    COMMAND ${GIT_EXECUTABLE} rev-parse --short=20 HEAD
    WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}"
    OUTPUT_VARIABLE rev_hash
    OUTPUT_STRIP_TRAILING_WHITESPACE
    ERROR_QUIET
  )

  execute_process(
    COMMAND ${GIT_EXECUTABLE} show -s --format=%ci
    WORKING_DIRECTORY "${CMAKE_SOURCE_DIR}"
    OUTPUT_VARIABLE rev_date
    OUTPUT_STRIP_TRAILING_WHITESPACE
    ERROR_QUIET
  )

  if(NOT rev_hash)
    # No valid ways available to find/set the revision/hash, so let's force some defaults
    message(STATUS "
    Could not find a proper repository signature (hash) - you may need to pull tags with git fetch -t
    Continuing anyway - note that the versionstring will be set to \"unknown 1970-01-01 00:00:00 (Archived)\"")
    set(rev_date "1970-01-01 00:00:00 +0000")
    set(rev_hash "unknown")
  endif()
endif()
configure_file("${CMAKE_CURRENT_SOURCE_DIR}/cmake/generators/revision.h.in" "${CMAKE_CURRENT_BINARY_DIR}/generated/revision.h" @ONLY)

set(supported_build ${SUPPORTED_CLIENT_BUILD})
configure_file(${CMAKE_CURRENT_SOURCE_DIR}/cmake/generators/Progression.h.in ${CMAKE_CURRENT_SOURCE_DIR}/src/shared/Progression.h)

# Generate migrations list
include(cmake/generators/migrations_list.h.cmake)

if(${CMAKE_VERSION} VERSION_LESS "3.16")
  if(USE_PCH AND NOT PCHSupport_FOUND)
    set(USE_PCH OFF CACHE BOOL
        "Use precompiled headers"
        FORCE)
    message(WARNING
      "No PCH for your system possible but USE_PCH was set to ON. Resetting it.\nUpdate to cmake 3.16 or newer to use PCH."
      )
  endif()
endif()

include(cmake/showoptions.cmake)

if(MODULES_MODULE_LIST)
  message(STATUS "Build modules         : ${MODULES}")
  foreach(SOURCE_MODULE ${MODULES_MODULE_LIST})
    ModuleNameToVariable("${SOURCE_MODULE}" MODULE_VARIABLE)
    if("${${MODULE_VARIABLE}}" STREQUAL "default")
      set(MODULE_EFFECTIVE_LINKAGE "${MODULES_DEFAULT_LINKAGE}")
    else()
      set(MODULE_EFFECTIVE_LINKAGE "${${MODULE_VARIABLE}}")
    endif()
    message(STATUS "  ${SOURCE_MODULE}: ${MODULE_EFFECTIVE_LINKAGE} (${MODULE_VARIABLE}=${${MODULE_VARIABLE}})")
  endforeach()
else()
  message(STATUS "Build modules         : ${MODULES} (no modules found)")
endif()

if(MODULES_DYNAMIC_LINKING_REQUIRED)
  message(STATUS "Module dynamic linking: Required")
else()
  message(STATUS "Module dynamic linking: Not required")
endif()

set(DEFINITIONS_RELEASE ${DEFINITIONS_RELEASE} NDEBUG)
set(DEFINITIONS_DEBUG ${DEFINITIONS_DEBUG} _DEBUG MANGOS_DEBUG)

# Some small tweaks for Visual Studio 7 and above.
if(MSVC)
  # Mark 32 bit executables large address aware so they can use > 2GB address space
  #if(PLATFORM MATCHES X86)
  #  set(CMAKE_EXE_LINKER_FLAGS "${CMAKE_EXE_LINKER_FLAGS} /LARGEADDRESSAWARE")
  #endif()

  set(MANGOS_CXX_FLAGS "${MANGOS_CXX_FLAGS} /bigobj")
endif()

set(CMAKE_SKIP_BUILD_RPATH FALSE)
set(CMAKE_BUILD_WITH_INSTALL_RPATH TRUE)
set(CMAKE_INSTALL_RPATH ${LIBS_DIR})
set(CMAKE_INSTALL_RPATH_USE_LINK_PATH TRUE)

if(WIN32)
  if(MANGOS_USE_EXTERNAL_OPENSSL)
    if(_EXT_OPENSSL_RUNTIME_DLLS_REL)
      install(
        FILES ${_EXT_OPENSSL_RUNTIME_DLLS_REL}
        DESTINATION ${LIBS_DIR}
        CONFIGURATIONS Release RelWithDebInfo MinSizeRel
      )
    endif()
    if(_EXT_OPENSSL_RUNTIME_DLLS_DBG)
      install(
        FILES ${_EXT_OPENSSL_RUNTIME_DLLS_DBG}
        DESTINATION ${LIBS_DIR}
        CONFIGURATIONS Debug
      )
    endif()
    install(
      FILES ${CMAKE_SOURCE_DIR}/dep/windows/lib/${DEP_ARCH}_release/libmySQL.dll
      DESTINATION ${LIBS_DIR}
      CONFIGURATIONS Release
    )
    install(
      FILES ${CMAKE_SOURCE_DIR}/dep/windows/lib/${DEP_DEBUG_DIR}/libmySQL.dll
      DESTINATION ${LIBS_DIR}
      CONFIGURATIONS Debug
    )
  else()
    install(
      FILES
        ${CMAKE_SOURCE_DIR}/dep/windows/lib/${DEP_ARCH}_release/libeay32.dll
        ${CMAKE_SOURCE_DIR}/dep/windows/lib/${DEP_ARCH}_release/libmySQL.dll
      DESTINATION ${LIBS_DIR}
      CONFIGURATIONS Release
    )
    install(
      FILES
        ${CMAKE_SOURCE_DIR}/dep/windows/lib/${DEP_DEBUG_DIR}/libeay32.dll
        ${CMAKE_SOURCE_DIR}/dep/windows/lib/${DEP_DEBUG_DIR}/libmySQL.dll
      DESTINATION ${LIBS_DIR}
      CONFIGURATIONS Debug
    )
  endif()
  if(PLATFORM MATCHES X86)
    # Copy dll's Windows needs
    install(
      FILES
        ${CMAKE_SOURCE_DIR}/dep/windows/lib/win32_release/dbghelp.dll
      DESTINATION ${LIBS_DIR}
      CONFIGURATIONS Release
    )
    install(
      FILES
        ${CMAKE_SOURCE_DIR}/dep/windows/lib/win32_debug/dbghelp.dll
      DESTINATION ${LIBS_DIR}
      CONFIGURATIONS Debug
    )
  endif()
endif()

if(XCODE)
  if(PLATFORM MATCHES X86)
    set(CMAKE_OSX_ARCHITECTURES i386)
  else()
    set(CMAKE_OSX_ARCHITECTURES x86_64)
  endif()
endif()


# Add definitions for all build types
# Don't place this above 'dep' subdirectory! Because of defines build will crash.
set(DEFINITIONS
  ${DEFINITIONS}
  DO_MYSQL
  TW_SOURCE_MODULES_DIR="${CMAKE_SOURCE_DIR}/modules"
)

if(WIN32)
  set(DEFINITIONS ${DEFINITIONS} WIN32 _WIN32)
  set(DEFINITIONS_RELEASE ${DEFINITIONS_RELEASE} _CRT_SECURE_NO_WARNINGS)
else()
  set(DEFINITIONS ${DEFINITIONS} SYSCONFDIR="${CONF_DIR}/")
endif()

if (ENABLE_MAILSENDER)
  set(DEFINITIONS ${DEFINITIONS} ENABLE_MAILSENDER)
endif()

if(TW_MODULE_CONFIG_LIST)
  string(REPLACE ";" "," TW_MODULE_CONFIG_LIST_CSV "${TW_MODULE_CONFIG_LIST}")
else()
  set(TW_MODULE_CONFIG_LIST_CSV "")
endif()
set(DEFINITIONS ${DEFINITIONS} TW_MODULE_CONFIG_LIST="${TW_MODULE_CONFIG_LIST_CSV}")

set_property(DIRECTORY PROPERTY COMPILE_DEFINITIONS ${DEFINITIONS})
set_property(DIRECTORY APPEND PROPERTY
  COMPILE_DEFINITIONS $<$<CONFIG:Debug>:${DEFINITIONS_DEBUG}>
)
set_property(DIRECTORY APPEND PROPERTY
  COMPILE_DEFINITIONS $<$<CONFIG:Release>:${DEFINITIONS_RELEASE}>
)

message(STATUS "MaNGOS CXX flags      : ${MANGOS_CXX_FLAGS}")

add_subdirectory(src)
add_subdirectory(dep)
add_subdirectory(modules)

if(TARGET mangosd AND TARGET modules)
  target_link_libraries(mangosd modules)
endif()

if(TARGET mangosd AND WORLDSERVER_DYNAMIC_MODULES_DEPENDENCIES)
  add_dependencies(mangosd ${WORLDSERVER_DYNAMIC_MODULES_DEPENDENCIES})
endif()

if(TARGET mangosd)
  if(WORLDSERVER_DYNAMIC_MODULES)
    string(REPLACE ";" "," TW_DYNAMIC_MODULES_CSV "${WORLDSERVER_DYNAMIC_MODULES}")
  else()
    set(TW_DYNAMIC_MODULES_CSV "")
  endif()

  if(WORLDSERVER_ENABLED_MODULES)
    string(REPLACE ";" "," TW_ENABLED_MODULES_CSV "${WORLDSERVER_ENABLED_MODULES}")
  else()
    set(TW_ENABLED_MODULES_CSV "")
  endif()

  target_compile_definitions(mangosd
    PRIVATE
      TW_DYNAMIC_MODULES="${TW_DYNAMIC_MODULES_CSV}"
      TW_MODULES_BUILD_DIRECTIVE="${CMAKE_BUILD_TYPE}"
      TW_DYNAMIC_MODULES_INSTALL_DIR="${MODULES_INSTALL_RUNTIME_DIR}")

  if(TARGET shared)
    target_compile_definitions(shared
      PRIVATE
        TW_ENABLED_MODULES="${TW_ENABLED_MODULES_CSV}")
  endif()
endif()

if (BUILD_EXTRACTORS OR BUILD_REALMMERGE)
    add_subdirectory(contrib)
endif()
