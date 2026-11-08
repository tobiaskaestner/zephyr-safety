/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * Fakes of the run queue functions of kernel/sched.c that kernel/timeslicing.c
 * calls (fake group sched_queue).
 *
 * z_time_slice() calls move_current_to_end_of_prio_q() when a time slice
 * ends. The fake records the call, so a test can see whether the end of a
 * slice gives the CPU to another thread. The fake does not change the run
 * queue or the cache of the ready queue.
 */

#ifndef KERNEL_UNIT_FAKES_SCHED_QUEUE_H_
#define KERNEL_UNIT_FAKES_SCHED_QUEUE_H_

#include <zephyr/kernel.h>
#include <zephyr/fff.h>

#ifdef __cplusplus
extern "C" {
#endif

#define SCHED_QUEUE_FFF_FAKES_LIST(FAKE) FAKE(move_current_to_end_of_prio_q)

DECLARE_FAKE_VOID_FUNC0(move_current_to_end_of_prio_q);

#ifdef __cplusplus
}
#endif

#endif /* KERNEL_UNIT_FAKES_SCHED_QUEUE_H_ */
