/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * Finding P7-b: a priority change of another thread preempts a cooperative
 * thread (register: claude/kernel-unit/tla/findings.md, configuration
 * MCScheduler_p7_coop).
 *
 * Trace (Zephyr priorities t1 = 0, t2 = -1, t3 = -2; t2 and t3 are
 * cooperative):
 *
 * 1. t3 waits on o1. t2 runs, t1 is ready.
 * 2. t2 gives o1: t3 is ready, t2 keeps the CPU (update_cache(0)).
 * 3. t2 calls k_thread_priority_set(t1, 0) (the same priority). In
 *    z_thread_prio_set(), update_cache(1) (sched.c:631) selects t3:
 *    should_preempt() returns true at kthread.h:248 because preempt_ok is
 *    not 0, before the test for a cooperative thread.
 *    z_reschedule_unlocked() (thread.c:1641) switches to t3.
 *
 * Variant (1 step, register "Variants"): t2 raises t1 above itself
 * (k_thread_priority_set(t1, -3)). The CPU switches to t1.
 *
 * Requirement (property CoopKeepsCpu, ZEP-SRS-2-14, reading Y1/C1): a
 * cooperative thread keeps the CPU until it calls k_yield() or blocks. A
 * priority change of another thread is neither. Thus no other thread runs
 * before k_thread_priority_set() returns to t2. The tests assert this. They
 * fail while the finding is open.
 */

#include <zephyr/kernel.h>
#include <zephyr/ztest.h>

#include <findings/fa.h>

#define ID "P7-b"
#define STACK 1024

enum tag {
	EV_T1_RUN,
	EV_T2_GAVE,
	EV_T2_SET,
	EV_T2_AFTER,
	EV_T3_RUN,
	EV_TAGS,
};

static const char *const tag_names[EV_TAGS] = {"t1_run", "t2_gave", "t2_set", "t2_after",
					       "t3_run"};

K_THREAD_STACK_DEFINE(t1_stack, STACK);
K_THREAD_STACK_DEFINE(t2_stack, STACK);
K_THREAD_STACK_DEFINE(t3_stack, STACK);
static struct k_thread t1, t2, t3;
static struct k_sem o1;

static void t1_entry(void *a, void *b, void *c)
{
	fa_ev(EV_T1_RUN, 0);
}

static void t3_entry(void *a, void *b, void *c)
{
	k_sem_take(&o1, K_FOREVER);
	fa_ev(EV_T3_RUN, 0);
}

static void t2_entry(void *new_prio, void *b, void *c)
{
	k_sem_give(&o1);
	fa_ev(EV_T2_GAVE, 0);
	fa_ev(EV_T2_SET, (uint16_t)(int)(intptr_t)new_prio);
	k_thread_priority_set(&t1, (int)(intptr_t)new_prio);
	fa_ev(EV_T2_AFTER, 0);
}

static void run(const char *test, int new_prio)
{
	k_sem_init(&o1, 0, 1);
	fa_ev_clear();

	/* The test thread has priority 10: t3 runs at once and waits. */
	k_thread_create(&t3, t3_stack, STACK, t3_entry, NULL, NULL, NULL, -2, 0, K_NO_WAIT);

	/* t1 and t2 become ready together; t2 (the higher) runs first. */
	k_sched_lock();
	k_thread_create(&t1, t1_stack, STACK, t1_entry, NULL, NULL, NULL, 0, 0, K_NO_WAIT);
	k_thread_create(&t2, t2_stack, STACK, t2_entry, (void *)(intptr_t)new_prio, NULL, NULL,
			-1, 0, K_NO_WAIT);
	k_sched_unlock();

	FA_REQUIRE(ID, k_thread_join(&t2, K_SECONDS(1)) == 0, "t2 did not end");
	FA_REQUIRE(ID, k_thread_join(&t3, K_SECONDS(1)) == 0, "t3 did not end");
	FA_REQUIRE(ID, k_thread_join(&t1, K_SECONDS(1)) == 0, "t1 did not end");
	fa_ev_dump(ID, tag_names, EV_TAGS);

	int gave = fa_ev_index(EV_T2_GAVE);
	int set = fa_ev_index(EV_T2_SET);
	int after = fa_ev_index(EV_T2_AFTER);
	int r1 = fa_ev_index(EV_T1_RUN);
	int r3 = fa_ev_index(EV_T3_RUN);

	FA_REQUIRE(ID, gave == 0, "t2 did not keep the CPU after the give");
	FA_REQUIRE(ID, set > gave && after > set, "event order");

	bool t1_in = (r1 > set && r1 < after);
	bool t3_in = (r3 > set && r3 < after);
	bool lost = t1_in || t3_in;

	fa_result(ID, lost, "test=%s new_prio=%d t1_ran_in_call=%d t3_ran_in_call=%d order=%s",
		  test, new_prio, t1_in, t3_in, fa_ev_order(tag_names, EV_TAGS));

	zassert_false(lost, "the cooperative thread t2 lost the CPU in k_thread_priority_set()");
}

ZTEST_EXPECT_FAIL(p7_b, test_1_priority_set_same_prio_keeps_coop_on_cpu);
ZTEST(p7_b, test_1_priority_set_same_prio_keeps_coop_on_cpu)
{
	run("priority_set_other_same_prio", 0);
}

ZTEST_EXPECT_FAIL(p7_b, test_2_priority_set_above_keeps_coop_on_cpu);
ZTEST(p7_b, test_2_priority_set_above_keeps_coop_on_cpu)
{
	run("priority_set_other_above", -3);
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

ZTEST_SUITE(p7_b, NULL, setup, NULL, NULL, teardown);
