#!/bin/sh
# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0
#
# The compiler launcher of the CBMC harness (kernel_unit_cbmc() in
# cmake/modules/kernel_unit.cmake). CMake runs: <launcher> <goto-cc> <log> <compiler>
# <arguments>. The script writes the arguments, one in each line, to <log>
# and runs goto-cc with them. The compiler name is dropped.
goto_cc=$1
log=$2
shift 3
mkdir -p "$(dirname "$log")"
printf '%s\n' "$@" > "$log"
exec "$goto_cc" "$@"
