/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * Finding P7-a: a priority change of the current thread acts as a yield
 * (register: claude/kernel-unit/tla/findings.md, configuration
 * MCScheduler_p7_tie).
 *
 * Trace (1 step): t1, t2, t3 are ready with Zephyr priority 1, the run
 * queue order is t1, t2, t3, and t1 runs. t1 calls
 * k_thread_priority_set(t1, 1). z_thread_prio_set() removes t1 from the run
 * queue and adds it again at the end of its priority (sched.c:606-608),
 * update_cache(1) (sched.c:631) selects t2, and z_reschedule_unlocked()
 * (thread.c:1641) switches to t2. t2 became ready later than t1.
 *
 * Requirement (property TieGoesToLongestReady, ZEP-SRS-2-13, reading R1):
 * among threads of the same priority, the thread that is ready for the
 * longest time runs. A priority change does not restart that time. Thus t1
 * keeps the CPU. The test asserts this. It fails while the finding is open.
 */

#include <zephyr/kernel.h>
#include <zephyr/ztest.h>

#include <findings/fa.h>

#define ID "P7-a"
#define STACK 1024

enum tag {
	EV_RUN,      /* arg: thread number */
	EV_T1_SET,   /* t1 calls k_thread_priority_set() */
	EV_T1_AFTER, /* k_thread_priority_set() returned to t1 */
	EV_TAGS,
};

static const char *const tag_names[EV_TAGS] = {"run", "t1_set", "t1_after"};

K_THREAD_STACK_ARRAY_DEFINE(stacks, 3, STACK);
static struct k_thread threads[3];

static void entry(void *n, void *b, void *c)
{
	int id = (int)(uintptr_t)n;

	fa_ev(EV_RUN, id);
	if (id == 1) {
		fa_ev(EV_T1_SET, 1);
		k_thread_priority_set(k_current_get(), 1);
		fa_ev(EV_T1_AFTER, 1);
	}
}

static int index_of_run(int id)
{
	for (int i = 0; i < fa_ev_count(); i++) {
		const struct fa_event *e = fa_ev_get(i);

		if (e->tag == EV_RUN && e->arg == id) {
			return i;
		}
	}
	return -1;
}

ZTEST_EXPECT_FAIL(p7_a, test_priority_set_of_self_keeps_cpu);
ZTEST(p7_a, test_priority_set_of_self_keeps_cpu)
{
	fa_ev_clear();

	/*
	 * Make the three threads ready under the scheduler lock, so that the
	 * run queue order is t1, t2, t3. k_sched_unlock() then switches to
	 * t1, the head of the run queue.
	 */
	k_sched_lock();
	for (int i = 0; i < 3; i++) {
		k_thread_create(&threads[i], stacks[i], STACK, entry, (void *)(uintptr_t)(i + 1),
				NULL, NULL, 1, 0, K_NO_WAIT);
	}
	k_sched_unlock();

	for (int i = 0; i < 3; i++) {
		FA_REQUIRE(ID, k_thread_join(&threads[i], K_SECONDS(1)) == 0, "t%d did not end",
			   i + 1);
	}
	fa_ev_dump(ID, tag_names, EV_TAGS);

	int set = fa_ev_index(EV_T1_SET);
	int after = fa_ev_index(EV_T1_AFTER);
	int t2 = index_of_run(2);
	int t3 = index_of_run(3);

	FA_REQUIRE(ID, index_of_run(1) == 0 && set >= 0 && after > set, "t1 did not run first");
	FA_REQUIRE(ID, t2 >= 0 && t3 >= 0, "t2 or t3 did not run");

	/* The finding: t2 (and t3) ran inside k_thread_priority_set() of t1. */
	bool yielded = (t2 > set && t2 < after);

	fa_result(ID, yielded, "test=priority_set_self_same_prio t2_ran_in_call=%d "
		  "t3_ran_in_call=%d order=%s", t2 > set && t2 < after, t3 > set && t3 < after,
		  fa_ev_order(tag_names, EV_TAGS));

	zassert_false(yielded, "t1 lost the CPU to t2 in k_thread_priority_set(t1, 1)");
}

static void *setup(void)
{
	fa_init(ID);
	return NULL;
}

static void teardown(void *f)
{
	fa_end(ID);
}

ZTEST_SUITE(p7_a, NULL, setup, NULL, NULL, teardown);
