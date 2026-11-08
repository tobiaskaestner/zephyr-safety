# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

# The trace check. TLC checks each recorded behavior of the sem unit tests
# (ksem/<config>/<test>.ndjson) against KSemTrace (see README.rst). The list
# is expected.txt.
#
# Target sany_trace: the parse check of KSemTrace.

tla_sany(trace DIRS ${CMAKE_CURRENT_SOURCE_DIR} LIBRARY ${TLA_SPEC_LIBRARY})
