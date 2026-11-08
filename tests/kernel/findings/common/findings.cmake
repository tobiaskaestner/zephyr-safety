# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

# Shared code of the finding apps. An app includes this file after
# find_package(Zephyr).

set(FA_COMMON_DIR ${CMAKE_CURRENT_LIST_DIR})

target_include_directories(app PRIVATE ${FA_COMMON_DIR}/include)
target_sources(app PRIVATE ${FA_COMMON_DIR}/src/fa.c)
target_sources_ifdef(CONFIG_FA_WATCH app PRIVATE ${FA_COMMON_DIR}/src/watch.c)

if(CONFIG_FA_RACE)
  target_sources(app PRIVATE ${FA_COMMON_DIR}/src/race.c)
  if(CONFIG_SOC_SERIES_STM32G4X)
    target_sources(app PRIVATE ${FA_COMMON_DIR}/src/port_stm32g4.c)
  else()
    message(FATAL_ERROR "CONFIG_FA_RACE: no timer port for ${BOARD}")
  endif()
endif()

# The git revision of the worktree goes into the BEGIN line of the app. A
# tree with changes gets the suffix "-dirty" (the run is not pinned).
execute_process(
  COMMAND git -C ${FA_COMMON_DIR} rev-parse --short=12 HEAD
  OUTPUT_VARIABLE FA_GIT_REV OUTPUT_STRIP_TRAILING_WHITESPACE
  RESULT_VARIABLE fa_git_result ERROR_QUIET)
if(NOT fa_git_result EQUAL 0)
  set(FA_GIT_REV unknown)
endif()
execute_process(
  COMMAND git -C ${FA_COMMON_DIR} status --porcelain
  OUTPUT_VARIABLE fa_git_status OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_QUIET)
if(NOT "${fa_git_status}" STREQUAL "")
  set(FA_GIT_REV ${FA_GIT_REV}-dirty)
endif()
target_compile_definitions(app PRIVATE FA_GIT_REV="${FA_GIT_REV}")
