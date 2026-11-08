# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

cmake_minimum_required(VERSION 3.28.0)

find_package(Zephyr COMPONENTS unittest REQUIRED HINTS $ENV{ZEPHYR_BASE})

project(kernel_unit_timeslicing)

include(${ZEPHYR_SAFETY_MODULE_DIR}/cmake/modules/kernel_unit.cmake)

# The unit boundary of kernel/timeslicing.c. These kernel-internal headers are
# real: timeslicing.h, the thread state and the priority helpers of kthread.h,
# the scheduler lock of kspinlock.h, and the headers that timeslicing.c
# includes through them (kswap.h, ipi.h, run_q.h, priority_q.h, kernel_internal.h,
# usage.h). ksched.h and timeout_q.h stay shadows: the group sched fakes the
# scheduler lock data and needs these shadows (the refusal state of the fake
# z_pend_curr(), the fakes of the thread timeouts). The real priority helper
# z_is_prio_higher() is a copy in the shadow ksched.h.
kernel_unit_real_headers(
  timeslicing kswap kthread run_q priority_q kspinlock ipi
  kernel_internal usage
)

# Below timeslicing.c: the scheduler lock of kernel/sched.c (group sched, the
# data _sched_spinlock), the run queue function of kernel/sched.c (group
# sched_queue), the timeouts (group timeout), the arch layer, the fatal errors
# and the data of init.c (_kernel and z_idle_threads).
kernel_unit_fakes(arch fatal init sched timeout sched_queue)
kernel_unit_fakes_ifdef(CONFIG_ASSERT assert)
kernel_unit_fakes_ifdef(CONFIG_SPIN_VALIDATE spinlock)

target_sources(testbinary PRIVATE src/test_timeslicing.c)
