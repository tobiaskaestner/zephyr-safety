# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

# The checks of the TLA+ specification. Each method has a folder:
#
#   mc/        the TLC model checks (scripts/tla/run_tlc.sh)
#   trace/     the trace check of the sem unit tests (scripts/tla/check_traces.py)
#   apalache/  the Apalache checks (scripts/tla/run_apalache.sh)
#
# This file is a CMake project, as a test application of Zephyr is. It
# needs no board:
#
#   cmake -S spec/tla/verification -B build/spec
#   cmake --build build/spec --target sany
#
# In a git worktree of this repository, west finds the checkout of the
# workspace, not the worktree. Give the worktree as the module:
#
#   cmake -S spec/tla/verification -B build/spec -DZEPHYR_MODULES=<worktree>
#
# This file checks the tools that all methods use, and adds the parse check
# of the modules of the spec (lib/, arch/arm/, kernel/: target sany_spec).
# The file of each method adds the parse check of its modules: sany_mc,
# sany_selftest, sany_trace and sany_apalache. The target sany parses all
# modules.
#
# The CMake files run no TLC model and no Apalache model. These runs go
# through probatrix (validation/formal/kernel-spec/).

cmake_minimum_required(VERSION 3.20.0)

project(zephyr_spec NONE)

# The component doc loads extensions, python, west, root and zephyr_module:
# the module discovery, no board and no Kconfig. (zephyr_default:zephyr_module
# fails in v4.5.0: it saves the YAML context build_info before it exists.)
find_package(Zephyr REQUIRED HINTS $ENV{ZEPHYR_BASE} COMPONENTS doc)

if(NOT DEFINED ZEPHYR_SAFETY_MODULE_DIR)
  message(FATAL_ERROR
    "The Zephyr module 'safety' was not found. Run in a west workspace "
    "that has it, or give it with -DZEPHYR_MODULES=<path of this repository>.")
endif()

# The module that Zephyr found must be this checkout. Else the cmake/
# folder of another checkout would be used without a message.
file(REAL_PATH ${ZEPHYR_SAFETY_MODULE_DIR} _safety_found)
file(REAL_PATH ${CMAKE_CURRENT_LIST_DIR}/../../.. _safety_here)
if(NOT _safety_found STREQUAL _safety_here)
  message(FATAL_ERROR
    "The Zephyr module 'safety' is ${_safety_found}, but this project is in "
    "${_safety_here}. Give this repository as the module: "
    "-DZEPHYR_MODULES=${_safety_here}")
endif()

# The CMake modules of the safety module, in the folder that Zephyr uses
# for its own (cmake/modules/).
list(APPEND CMAKE_MODULE_PATH ${ZEPHYR_SAFETY_MODULE_DIR}/cmake/modules)

include(spec_tool_missing)
include(tla)

# The scripts of the checks are Python scripts.
find_package(Python3 COMPONENTS Interpreter QUIET)
if(NOT Python3_FOUND)
  spec_tool_missing("python3"
    "install Python 3 and put it on PATH, or set Python3_EXECUTABLE")
endif()
message(STATUS "Python 3:    ${Python3_EXECUTABLE} (${Python3_VERSION})")

# The modules of the spec. The modules of each method import them.
cmake_path(GET CMAKE_CURRENT_SOURCE_DIR PARENT_PATH TLA_SPEC_DIR)
set(TLA_SPEC_LIBRARY
  ${TLA_SPEC_DIR}/lib
  ${TLA_SPEC_DIR}/arch/arm
  ${TLA_SPEC_DIR}/kernel)

tla_sany(spec DIRS ${TLA_SPEC_LIBRARY} LIBRARY ${TLA_SPEC_LIBRARY})

add_subdirectory(mc)
add_subdirectory(trace)
add_subdirectory(apalache)
