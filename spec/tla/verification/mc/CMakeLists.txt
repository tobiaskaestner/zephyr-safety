# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

# The TLC model checks. Each module of the spec has a folder with its
# models, with the path of the module (arch/arm, kernel/sem, ...), and the
# file mc.yaml with the runs of these models. kconfig.yaml (the Kconfig
# values of the model configurations) is here.
#
# Target sany_mc: the parse check of the models. A model imports the
# modules of the spec and the models of its folder.
#
# Target sany_selftest: the parse check of the selftest of TLC
# (scripts/tla/selftest). run_tlc.sh runs it with TLC_SUITE=selftest, and
# probatrix runs it before the models.
#
# The run targets run TLC on the runs of the files mc.yaml, without the
# sensitivity runs (scripts/tla/run_tlc.sh):
#
#   mc               all runs
#   mc-<a>           the runs of the files mc.yaml below <a>/ (mc-arch,
#                    mc-kernel)
#   mc-<a>-<b>       the runs of <a>/<b>/mc.yaml (mc-arch-arm,
#                    mc-kernel-sem, mc-kernel-scheduler, ...)
#   mc-selftest      the selftest of TLC
#
# A target runs run_tlc.sh once, with TLC_FOLDER. The runs of a target run
# with TLC_JOBS processes at the same time (cache variable, default 1). The
# cache variables TLC_TAGS and TLC_EXCLUDE_TAGS select runs by their tags,
# for example -DTLC_EXCLUDE_TAGS=slow leaves out the long runs, and
# -DTLC_TAGS=sensitivity selects the sensitivity runs. With
# TLC_PROGRESS (default ON), each run prints its progress while TLC runs.
# TLC_COLOR (auto, always or never) sets the colors of that output. The
# output is in <build>/out/<target>/: summary.md, results.tsv and the log
# of each run. The targets run each time: TLC writes no file that CMake can
# compare. They are local runs. The evidence runs go through probatrix.
#
# The runner <build>/tlc runs the runs of one model, all of them or some
# configs (scripts/tla/tlc.py, with the jar, Java and Python of the
# configure step):
#
#   build/spec/tlc MCKSem --config poll --config two_sems
#   source <(build/spec/tlc --completion zsh)    # completion of models and configs

# Each folder below mc/ with a module.
file(GLOB_RECURSE models CONFIGURE_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/*.tla)
set(dirs)
foreach(model ${models})
  get_filename_component(dir ${model} DIRECTORY)
  list(APPEND dirs ${dir})
endforeach()
list(REMOVE_DUPLICATES dirs)
list(SORT dirs)

tla_sany(mc DIRS ${dirs} LIBRARY ${TLA_SPEC_LIBRARY})
tla_sany(selftest DIRS ${ZEPHYR_SAFETY_MODULE_DIR}/scripts/tla/selftest)

set(TLC_JOBS 1 CACHE STRING
  "The TLC processes that run at the same time in a target mc* (TLC_JOBS of run_tlc.sh)")
set(TLC_TAGS "" CACHE STRING
  "The targets mc* run only the runs with at least one of these tags (TLC_TAGS of run_tlc.sh; sensitivity: the sensitivity runs). Empty: all runs without the tag sensitivity")
set(TLC_EXCLUDE_TAGS "" CACHE STRING
  "The targets mc* leave out the runs with one of these tags, for example slow (TLC_EXCLUDE_TAGS of run_tlc.sh)")
set(TLC_COLOR auto CACHE STRING
  "The colors of the output of the targets mc*: auto (if the output is a terminal and NO_COLOR is not set), always or never")
set_property(CACHE TLC_COLOR PROPERTY STRINGS auto always never)
option(TLC_PROGRESS "The targets mc* print the progress of each run while TLC runs (TLC_PROGRESS of run_tlc.sh)" ON)
set(TLC_MEM_BUDGET "" CACHE STRING
  "The sum of the heaps of the runs that run at the same time, for example 16g (TLC_MEM_BUDGET of run_tlc.sh). Empty: the default of run_tlc.sh")

# Each folder with a mc.yaml, and each folder above it below mc/.
file(GLOB_RECURSE runs_files CONFIGURE_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/*/mc.yaml)
set(folders)
foreach(file ${runs_files})
  get_filename_component(dir ${file} DIRECTORY)
  file(RELATIVE_PATH rel ${CMAKE_CURRENT_SOURCE_DIR} ${dir})
  string(REPLACE "/" ";" parts ${rel})
  set(folder "")
  foreach(part ${parts})
    if(folder)
      set(folder "${folder}/${part}")
    else()
      set(folder "${part}")
    endif()
    list(APPEND folders ${folder})
  endforeach()
endforeach()
list(REMOVE_DUPLICATES folders)
list(SORT folders)

# _mc_target(<target> <comment> [<VAR>=<value> ...]): a target that runs
# run_tlc.sh with the environment of the configure step and the variables.
function(_mc_target name comment)
  set(env
    TLA2TOOLS=${TLA2TOOLS_JAR}
    JAVA=${Java_JAVA_EXECUTABLE}
    PYTHON=${Python3_EXECUTABLE}
    TLC_JOBS=${TLC_JOBS}
    TLC_OUT=${CMAKE_BINARY_DIR}/out/${name}
    ${ARGN})
  foreach(var TLC_MEM_BUDGET TLC_TAGS TLC_EXCLUDE_TAGS)
    if(${var})
      list(APPEND env "${var}=${${var}}")
    endif()
  endforeach()
  if(TLC_PROGRESS)
    list(APPEND env TLC_PROGRESS=1)
  endif()
  list(APPEND env TLC_COLOR=${TLC_COLOR})
  add_custom_target(${name}
    COMMAND ${CMAKE_COMMAND} -E env ${env} ${ZEPHYR_SAFETY_MODULE_DIR}/scripts/tla/run_tlc.sh
    COMMENT "${comment}"
    USES_TERMINAL
    VERBATIM)
endfunction()

_mc_target(mc "TLC: all runs of verification/mc/")
add_dependencies(mc sany_spec sany_mc)
foreach(folder ${folders})
  string(REPLACE "/" "-" name "mc-${folder}")
  _mc_target(${name} "TLC: the runs of verification/mc/${folder}/" TLC_FOLDER=${folder})
  add_dependencies(${name} sany_spec sany_mc)
endforeach()
_mc_target(mc-selftest "TLC: the selftest of TLC (scripts/tla/selftest)" TLC_SUITE=selftest)
add_dependencies(mc-selftest sany_selftest)

# The runner <build>/tlc.
file(CONFIGURE OUTPUT ${CMAKE_BINARY_DIR}/tlc @ONLY CONTENT [=[#!/bin/sh
# Written by the configure step of spec/tla/verification: scripts/tla/tlc.py
# with the jar, Java and Python of that step. The output goes to @CMAKE_BINARY_DIR@/out.
TLA2TOOLS='@TLA2TOOLS_JAR@' JAVA='@Java_JAVA_EXECUTABLE@' PYTHON='@Python3_EXECUTABLE@' \
TLC_OUT_ROOT='@CMAKE_BINARY_DIR@/out' TLC_JOBS='@TLC_JOBS@' \
exec '@Python3_EXECUTABLE@' '@ZEPHYR_SAFETY_MODULE_DIR@/scripts/tla/tlc.py' "$@"
]=])
file(CHMOD ${CMAKE_BINARY_DIR}/tlc
  PERMISSIONS OWNER_READ OWNER_WRITE OWNER_EXECUTE GROUP_READ GROUP_EXECUTE WORLD_READ WORLD_EXECUTE)
