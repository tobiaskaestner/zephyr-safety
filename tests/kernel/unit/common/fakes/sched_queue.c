/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/* Fakes of kernel/sched.c called by kernel/timeslicing.c (fake group sched_queue). See fakes/sched_queue.h. */

#include <zephyr/ztest.h>
#include <fakes/sched_queue.h>

DEFINE_FAKE_VOID_FUNC0(move_current_to_end_of_prio_q);

static void sched_queue_fakes_reset(const struct ztest_unit_test *test, void *fixture)
{
	ARG_UNUSED(test);
	ARG_UNUSED(fixture);

	SCHED_QUEUE_FFF_FAKES_LIST(RESET_FAKE);
}

ZTEST_RULE(sched_queue_fakes_reset, sched_queue_fakes_reset, NULL);
