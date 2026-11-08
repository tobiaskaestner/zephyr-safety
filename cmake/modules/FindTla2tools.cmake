# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

# Find tla2tools.jar.
#
# Search order:
#   1. the cache variable TLA2TOOLS_JAR
#   2. the environment variable TLA2TOOLS (used by scripts/tla/run_tlc.sh and
#      scripts/tla/check_traces.py)
#   3. common places: ~/.cache/tla2tools.jar, ~/.cache/tla2tools*/tla2tools.jar
#
# A jar must have the classes tlc2.TLC and tla2sany.SANY, and the standard
# module Json (verification/trace/KSemTrace.tla imports it; older releases
# lack it). A jar from 1 or 2 that fails this check is an error. In 3, the
# search skips such a jar.
#
# The pinned jar: the jar with the hash of scripts/tla/tla2tools.sha256. The
# run scripts (run_tlc.sh, check_traces.py) accept only this jar. In 3, the
# search takes the pinned jar if one of the common places has it, else the
# first usable jar. A jar that is not the pinned jar gives a warning: SANY
# works with it, but the TLC runs stop.
#
# Result variables:
#   Tla2tools_FOUND      true if a jar was found
#   Tla2tools_PINNED     true if the jar is the pinned jar
#   TLA2TOOLS_JAR        path of the jar (cache variable)
#   Tla2tools_VERSION    version text of TLC, empty if it is not known
#
# The jar needs Java: the module also finds a Java runtime (FindJava,
# Java_JAVA_EXECUTABLE).

include(${CMAKE_CURRENT_LIST_DIR}/spec_tool_missing.cmake)

# Java: a runtime is enough.
find_package(Java COMPONENTS Runtime QUIET)
if(NOT Java_FOUND)
  spec_tool_missing("java (a JRE)"
    "install a Java runtime and put java on PATH, or set JAVA_HOME")
endif()

set(_tla2tools_hint "set the cache variable TLA2TOOLS_JAR (-DTLA2TOOLS_JAR=<path>) \
or the environment variable TLA2TOOLS to the path of tla2tools.jar, or put the \
jar at ~/.cache/tla2tools.jar")

# _tla2tools_check(<jar> <result variable>)
# The result is empty if the jar is good, else the reason.
function(_tla2tools_check jar result)
  if(NOT EXISTS "${jar}")
    set(${result} "the file does not exist" PARENT_SCOPE)
    return()
  endif()
  # A jar is a zip file: list it with cmake -E tar.
  execute_process(
    COMMAND ${CMAKE_COMMAND} -E tar tf "${jar}"
    RESULT_VARIABLE rc OUTPUT_VARIABLE list ERROR_QUIET)
  if(NOT rc EQUAL 0)
    set(${result} "it is not a readable jar file" PARENT_SCOPE)
    return()
  endif()
  foreach(entry tlc2/TLC.class tla2sany/SANY.class tla2sany/StandardModules/Json.tla)
    string(FIND "${list}" "${entry}" pos)
    if(pos EQUAL -1)
      set(${result} "it has no ${entry}" PARENT_SCOPE)
      return()
    endif()
  endforeach()
  set(${result} "" PARENT_SCOPE)
endfunction()

# The hash of the pinned jar: the first word of the pin file.
file(STRINGS ${CMAKE_CURRENT_LIST_DIR}/../../scripts/tla/tla2tools.sha256 _tla2tools_pin LIMIT_COUNT 1)
string(REGEX MATCH "^[0-9a-f]+" _tla2tools_pin "${_tla2tools_pin}")

if(TLA2TOOLS_JAR)
  set(_tla2tools_source "TLA2TOOLS_JAR")
  set(_tla2tools_jar "${TLA2TOOLS_JAR}")
elseif(NOT "$ENV{TLA2TOOLS}" STREQUAL "")
  set(_tla2tools_source "TLA2TOOLS")
  set(_tla2tools_jar "$ENV{TLA2TOOLS}")
endif()

if(_tla2tools_source)
  _tla2tools_check("${_tla2tools_jar}" _why)
  if(_why)
    spec_tool_missing("tla2tools.jar"
      "${_tla2tools_source} is '${_tla2tools_jar}', but ${_why}. Fix it, or ${_tla2tools_hint}")
  endif()
else()
  file(GLOB _tla2tools_found "$ENV{HOME}/.cache/tla2tools*/tla2tools.jar")
  foreach(_c "$ENV{HOME}/.cache/tla2tools.jar" ${_tla2tools_found})
    _tla2tools_check("${_c}" _why)
    if(_why)
      list(APPEND _tla2tools_skipped "${_c} (${_why})")
      continue()
    endif()
    file(SHA256 "${_c}" _hash)
    if(_hash STREQUAL _tla2tools_pin)
      set(_tla2tools_jar "${_c}")
      break()
    endif()
    if(NOT _tla2tools_jar)
      set(_tla2tools_jar "${_c}")
    endif()
  endforeach()
  if(NOT _tla2tools_jar)
    string(REPLACE ";" ", " _skipped "${_tla2tools_skipped}")
    spec_tool_missing("tla2tools.jar"
      "no usable jar in the common places. Skipped: ${_skipped}. ${_tla2tools_hint}")
  endif()
endif()

set(TLA2TOOLS_JAR "${_tla2tools_jar}" CACHE FILEPATH "Path of tla2tools.jar" FORCE)

file(SHA256 "${TLA2TOOLS_JAR}" _hash)
if(_hash STREQUAL _tla2tools_pin)
  set(Tla2tools_PINNED TRUE)
else()
  set(Tla2tools_PINNED FALSE)
  message(WARNING
    "${TLA2TOOLS_JAR} is not the pinned jar (scripts/tla/tla2tools.sha256). "
    "SANY works with it, but the TLC runs stop. Give the pinned jar with "
    "-DTLA2TOOLS_JAR=<path>, or remove the cache entry (-UTLA2TOOLS_JAR) "
    "so that the search runs again.")
endif()

# The version text: TLC prints it before it rejects the option -version
# (no model is checked).
set(Tla2tools_VERSION "")
if(Java_JAVA_EXECUTABLE)
  execute_process(
    COMMAND ${Java_JAVA_EXECUTABLE} -cp "${TLA2TOOLS_JAR}" tlc2.TLC -version
    RESULT_VARIABLE _rc OUTPUT_VARIABLE _out ERROR_VARIABLE _err
    TIMEOUT 30)
  string(REGEX MATCH "TLC2 Version [^\n]*" Tla2tools_VERSION "${_out}${_err}")
endif()

set(Tla2tools_FOUND TRUE)
