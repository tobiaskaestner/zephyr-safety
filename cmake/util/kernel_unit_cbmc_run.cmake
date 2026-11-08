# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

# One CBMC run of kernel_unit_cbmc() (cmake -P). Input variables:
#   GOTO_BINARY, ENTRY, OUT_DIR, GOTO_INSTRUMENT, CBMC, CBMC_OPTIONS
#
# A callee without a body gets an assert(false) body: the call fails if the
# harness reaches it (CBMC would give it a free result and no side effect).
# Then CBMC runs twice with the same options: the plain log (cbmc.txt) and
# the JSON result (cbmc.json, --json-ui). Each run gives the exit status 0
# (all properties hold) or 10 (a property fails). Another status stops the
# build. cbmc.rc holds the status of the plain run. It is the output that
# tells make that the run is done.

file(MAKE_DIRECTORY ${OUT_DIR})

execute_process(
  COMMAND ${GOTO_INSTRUMENT} --generate-function-body "(?!__CPROVER|nondet_).*"
          --generate-function-body-options assert-false
          ${GOTO_BINARY} ${OUT_DIR}/harness-nb.goto
  OUTPUT_QUIET
  RESULT_VARIABLE rc_instrument)
if(NOT rc_instrument EQUAL 0)
  message(FATAL_ERROR "goto-instrument failed (exit status ${rc_instrument})")
endif()

foreach(mode txt json)
  set(extra)
  if(mode STREQUAL "json")
    set(extra --json-ui)
  endif()
  execute_process(
    COMMAND ${CBMC} ${OUT_DIR}/harness-nb.goto --function ${ENTRY} ${CBMC_OPTIONS} ${extra}
    OUTPUT_FILE ${OUT_DIR}/cbmc.${mode}
    ERROR_FILE ${OUT_DIR}/cbmc.${mode}.err
    RESULT_VARIABLE rc_${mode})
  if(NOT (rc_${mode} EQUAL 0 OR rc_${mode} EQUAL 10))
    message(FATAL_ERROR "cbmc failed (exit status ${rc_${mode}}), see ${OUT_DIR}/cbmc.${mode}")
  endif()
endforeach()
if(NOT rc_txt EQUAL rc_json)
  message(FATAL_ERROR "cbmc: the exit status differs between the runs (${rc_txt}, ${rc_json})")
endif()
file(WRITE ${OUT_DIR}/cbmc.rc "${rc_txt}\n")
