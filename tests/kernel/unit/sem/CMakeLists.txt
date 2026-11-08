# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

cmake_minimum_required(VERSION 3.28.0)

find_package(Zephyr COMPONENTS unittest REQUIRED HINTS $ENV{ZEPHYR_BASE})

project(kernel_unit_sem)

include(${ZEPHYR_SAFETY_MODULE_DIR}/cmake/modules/kernel_unit.cmake)

if(CONFIG_KERNEL_UNIT_SEM_REAL_SCHED)
  # The scenario kernel.unit.sem.real_sched: the scheduler is the real
  # kernel/sched.c on the model of the platform, as in the application
  # sched. The unit boundary below sem.c is the one of that application.
  kernel_unit_real_headers(
    kswap ksched kthread metairq run_q priority_q wait_q kspinlock scheduler
    kernel_internal timeout_q timeslicing ipi usage
  )
  kernel_unit_fakes(arch fatal init timeout timeslicing thread platform)
else()
  kernel_unit_fakes(arch sched fatal kernel_internal init sched_ref)
endif()
kernel_unit_fakes_ifdef(CONFIG_OBJ_CORE obj_core)
kernel_unit_fakes_ifdef(CONFIG_ASSERT assert)
kernel_unit_fakes_ifdef(CONFIG_SPIN_VALIDATE spinlock)
kernel_unit_fakes_ifdef(CONFIG_USERSPACE syscall_handler kobject)
kernel_unit_fakes_ifdef(CONFIG_KERNEL_UNIT_TRACE trace)

if(CONFIG_KERNEL_UNIT_TRACE)
  # The Kconfig values of the build that the model KSem depends on, for the
  # trace check (scripts/tla/check_traces.py).
  kernel_unit_trace_kconfig(KSem)
endif()

target_sources(testbinary PRIVATE src/test_sem.c)

if(CONFIG_KERNEL_UNIT_CBMC)
  # The CBMC check of k_sem. The unit source is the cache variable
  # KERNEL_UNIT_CBMC_SEM_C (default: the tree's kernel/sem.c).
  # KERNEL_UNIT_CBMC_MUTANT_DIR names a folder <fn>/<mutant>.c of changed
  # copies (cbmc/mutants.py).
  kernel_unit_cbmc(
    HARNESS ${CMAKE_CURRENT_SOURCE_DIR}/cbmc/ksem_harness.c
    FUNCTIONS give take
    SOURCE_VAR KERNEL_UNIT_CBMC_SEM_C
    SOURCE_MACRO SEM_C
    RTC_MACRO KSEM_RUNTIME_CHECKS
    REACH_MACRO KSEM_REACH
    REFERENCE src/test_sem.c)
endif()
