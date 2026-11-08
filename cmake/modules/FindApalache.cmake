# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

# Find apalache-mc.
#
# Search order: apalache-mc on PATH, then $APALACHE_HOME/bin/apalache-mc
# (APALACHE_HOME is the variable of scripts/tla/run_apalache.sh). The cache
# variable APALACHE_HOME can also give the directory.
#
# Result variables:
#   Apalache_FOUND       true if apalache-mc was found
#   APALACHE_MC          path of apalache-mc (cache variable)
#   Apalache_VERSION     output of "apalache-mc version", empty if unknown
#
# No version pin: that stays with the probatrix experiments.

include(${CMAKE_CURRENT_LIST_DIR}/spec_tool_missing.cmake)

if(NOT APALACHE_HOME AND DEFINED ENV{APALACHE_HOME})
  set(APALACHE_HOME "$ENV{APALACHE_HOME}")
endif()

find_program(APALACHE_MC apalache-mc
  HINTS ${APALACHE_HOME}/bin
  DOC "Path of apalache-mc")

if(NOT APALACHE_MC)
  spec_tool_missing("apalache-mc"
    "put apalache-mc on PATH, or set APALACHE_HOME (environment variable or \
-DAPALACHE_HOME=<dir>) to the unpacked release, so that \
\$APALACHE_HOME/bin/apalache-mc exists")
endif()

execute_process(
  COMMAND ${APALACHE_MC} version
  RESULT_VARIABLE _rc OUTPUT_VARIABLE _out ERROR_QUIET
  TIMEOUT 60)
if(_rc EQUAL 0)
  string(STRIP "${_out}" Apalache_VERSION)
else()
  set(Apalache_VERSION "")
endif()

set(Apalache_FOUND TRUE)
