# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

# Script mode: parse one TLA+ module with SANY and write a stamp file.
#
#   cmake -DJAVA=<java> -DJAR=<tla2tools.jar> -DLIBRARY=<dir:dir:...>
#         -DTMPDIR=<dir> -DMODULE=<file.tla> -DSTAMP=<stamp file> -P run_sany.cmake
#
# SANY can exit with 0 after a parse error in some versions, so this script
# also looks for the error text in the output.

file(MAKE_DIRECTORY ${TMPDIR})
execute_process(
  COMMAND ${JAVA} -Djava.io.tmpdir=${TMPDIR} -DTLA-Library=${LIBRARY} -cp ${JAR} tla2sany.SANY ${MODULE}
  RESULT_VARIABLE rc
  OUTPUT_VARIABLE out
  ERROR_VARIABLE err)

if(NOT rc EQUAL 0 OR "${out}${err}" MATCHES "\\*\\*\\* (Parse|Abort|Errors)|Fatal errors|Cannot find source|Semantic errors")
  message(FATAL_ERROR "SANY failed for ${MODULE} (exit ${rc})\n${out}${err}")
endif()

get_filename_component(stamp_dir ${STAMP} DIRECTORY)
file(MAKE_DIRECTORY ${stamp_dir})
file(WRITE ${STAMP} "${out}")
