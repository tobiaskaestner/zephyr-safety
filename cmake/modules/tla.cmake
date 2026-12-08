# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

# The parse check of TLA+ modules with SANY.
#
#   include(tla)
#   tla_sany(<name> DIRS <dir>... [LIBRARY <dir>...])
#
# tla_sany() parses each module <dir>/*.tla of DIRS with SANY. Each module
# is one custom command with a stamp file, so a second build parses only
# the modules that changed. The target sany_<name> builds the stamps of the
# call. The target sany depends on each target sany_<name>, and the default
# target all builds sany.
#
# LIBRARY is the module search path of SANY (-DTLA-Library). SANY also
# searches the folder of the module, so each command runs there. A module
# can import the modules of its folder and of the LIBRARY folders: a change
# in one of these modules parses the module again. A parse error fails the
# target.
#
# Including this file finds Java and tla2tools.jar (FindTla2tools.cmake).

include_guard(GLOBAL)

find_package(Tla2tools REQUIRED)

message(STATUS "Java:        ${Java_JAVA_EXECUTABLE} (${Java_VERSION})")
message(STATUS "tla2tools:   ${TLA2TOOLS_JAR} (${Tla2tools_VERSION})")

function(tla_sany name)
  cmake_parse_arguments(PARSE_ARGV 1 arg "" "" "DIRS;LIBRARY")
  if(arg_UNPARSED_ARGUMENTS OR NOT arg_DIRS)
    message(FATAL_ERROR "tla_sany(${name}): usage: tla_sany(<name> DIRS <dir>... [LIBRARY <dir>...])")
  endif()
  list(JOIN arg_LIBRARY ":" library)

  set(importable)
  foreach(dir ${arg_LIBRARY})
    file(GLOB mods CONFIGURE_DEPENDS ${dir}/*.tla)
    list(APPEND importable ${mods})
  endforeach()

  set(run_sany ${ZEPHYR_SAFETY_MODULE_DIR}/cmake/util/run_sany.cmake)
  set(stamps)
  foreach(dir ${arg_DIRS})
    file(GLOB mods CONFIGURE_DEPENDS ${dir}/*.tla)
    if(NOT mods)
      message(FATAL_ERROR "tla_sany(${name}): no module in ${dir}")
    endif()
    foreach(mod ${mods})
      # The path in the repository, so the stamps of all calls are in one tree.
      file(RELATIVE_PATH rel ${ZEPHYR_SAFETY_MODULE_DIR} ${mod})
      set(stamp ${CMAKE_BINARY_DIR}/sany/${rel}.stamp)
      add_custom_command(
        OUTPUT ${stamp}
        COMMAND ${CMAKE_COMMAND}
          -DJAVA=${Java_JAVA_EXECUTABLE}
          -DJAR=${TLA2TOOLS_JAR}
          -DLIBRARY=${library}
          -DTMPDIR=${CMAKE_BINARY_DIR}/sany-tmp
          -DMODULE=${mod}
          -DSTAMP=${stamp}
          -P ${run_sany}
        DEPENDS ${mods} ${importable} ${run_sany}
        WORKING_DIRECTORY ${dir}
        COMMENT "SANY ${rel}"
        VERBATIM)
      list(APPEND stamps ${stamp})
    endforeach()
  endforeach()

  add_custom_target(sany_${name} DEPENDS ${stamps})
  if(NOT TARGET sany)
    add_custom_target(sany ALL)
  endif()
  add_dependencies(sany sany_${name})
endfunction()
