# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

cmake_minimum_required(VERSION 3.28.0)

find_package(Zephyr COMPONENTS unittest REQUIRED HINTS $ENV{ZEPHYR_BASE})

project(kernel_unit_mutex)

include(${ZEPHYR_SAFETY_MODULE_DIR}/cmake/modules/kernel_unit.cmake)

# Do not link the group mutex: it fakes k_mutex_lock() and k_mutex_unlock().
# mutex.c has LOG_DBG() calls. At -O0 they are in the code also below the log
# level DBG, so the build always needs the group log_minimal.
kernel_unit_fakes(arch sched fatal init log_minimal)
kernel_unit_fakes_ifdef(CONFIG_OBJ_CORE obj_core)
kernel_unit_fakes_ifdef(CONFIG_ASSERT assert)
kernel_unit_fakes_ifdef(CONFIG_SPIN_VALIDATE spinlock)
kernel_unit_fakes_ifdef(CONFIG_USERSPACE syscall_handler kobject)

target_sources(testbinary PRIVATE src/test_mutex.c)
