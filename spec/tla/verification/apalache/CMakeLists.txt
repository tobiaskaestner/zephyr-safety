# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

# The Apalache checks: the type checks and the inductive invariants. The
# list is expected.txt.
#
# Target sany_apalache: the parse check of the Apalache modules. They
# import MCScheduler and MCWaitQueue of the TLC models, so these folders of
# mc/ are on the module path.

find_package(Apalache REQUIRED)
message(STATUS "Apalache:    ${APALACHE_MC} (${Apalache_VERSION})")

cmake_path(GET CMAKE_CURRENT_SOURCE_DIR PARENT_PATH verification)
tla_sany(apalache DIRS ${CMAKE_CURRENT_SOURCE_DIR}
  LIBRARY ${TLA_SPEC_LIBRARY}
          ${verification}/mc/kernel/scheduler
          ${verification}/mc/kernel/waitqueue)
