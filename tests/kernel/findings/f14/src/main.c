/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * Finding F14: k_thread_abort() makes the joiners ready without a
 * reschedule point (register: claude/kernel-unit/tla/findings.md,
 * configurations MCScheduler_f14_join and MCScheduler_f14_join_pendsv).
 *
 * Trace (Zephyr priorities t1 = 1, t2 = 1, t3 = 0, all preemptible):
 *
 * 1. t2 waits on "never" (it is the target of the abort).
 * 2. t3 runs and calls k_thread_join(t2, K_FOREVER).
 * 3. t1 runs and calls k_thread_abort(t2). halt_thread() wakes the joiners
 *    (unpend_all(), sched.c:899): t3 is ready with the return value 0 and
 *    has a higher priority than t1. update_cache(1) (sched.c:914) makes t3
 *    the cache. z_thread_halt() ends with z_sched_spinlock_unlock()
 *    (sched.c:359): no reschedule.
 * 4. t1 keeps the CPU until the next interrupt exit.
 *
 * Requirement (property PreemptibleRunsHighest, ZEP-SRS-2-9, ZEP-SRS-2-12):
 * when a thread of higher priority becomes ready, it preempts a preemptible
 * thread at once. Thus t3 must run before k_thread_abort() returns to t1.
 * The test asserts this. It fails while the finding is open.
 */

#include <zephyr/kernel.h>
#include <zephyr/ztest.h>

#include <findings/fa.h>
#include <findings/watch.h>

#define ID "F14"
#define STACK 1024

K_THREAD_STACK_DEFINE(t1_stack, STACK);
K_THREAD_STACK_DEFINE(t2_stack, STACK);
K_THREAD_STACK_DEFINE(t3_stack, STACK);
static struct k_thread t1, t2, t3;
static struct k_sem never;

static struct fa_trial *trial;
static volatile int join_ret;

static void t2_entry(void *a, void *b, void *c)
{
	k_sem_take(&never, K_FOREVER);
}

static void t3_entry(void *a, void *b, void *c)
{
	int ret = k_thread_join(&t2, K_FOREVER);

	fa_watch_mark();
	join_ret = ret;
}

static void t1_entry(void *mode, void *b, void *c)
{
	k_thread_abort(&t2);
	uint32_t op_end = fa_cyc();

	fa_watch_spin((enum fa_end_mode)(uintptr_t)mode, op_end, trial);
}

static void one_trial(int op, enum fa_end_mode mode, struct fa_trial *t)
{
	ARG_UNUSED(op);
	trial = t;
	join_ret = -1;
	k_sem_init(&never, 0, 1);
	fa_watch_arm();

	/* The test thread has priority 10: each new thread runs at once. */
	k_thread_create(&t2, t2_stack, STACK, t2_entry, NULL, NULL, NULL, 1, 0, K_NO_WAIT);
	k_thread_create(&t3, t3_stack, STACK, t3_entry, NULL, NULL, NULL, 0, 0, K_NO_WAIT);
	FA_REQUIRE(ID, !fa_watch_seen(), "the join of t3 returned before the abort");
	k_thread_create(&t1, t1_stack, STACK, t1_entry, (void *)(uintptr_t)mode, NULL, NULL, 1,
			0, K_NO_WAIT);

	FA_REQUIRE(ID, k_thread_join(&t1, K_SECONDS(2)) == 0, "t1 did not end");
	FA_REQUIRE(ID, k_thread_join(&t3, K_SECONDS(1)) == 0, "t3 did not end");
	FA_REQUIRE(ID, k_thread_join(&t2, K_SECONDS(1)) == 0, "t2 is not dead");
	FA_REQUIRE(ID, join_ret == 0, "k_thread_join() returned %d", join_ret);
}

ZTEST_EXPECT_FAIL(f14, test_abort_preempts_for_woken_joiner);
ZTEST(f14, test_abort_preempts_for_woken_joiner)
{
	struct fa_trial_stats s[FA_END_MODES];
	uint32_t delayed = 0;

	fa_run_trials(ID, "abort_join", 0, one_trial, s);
	for (int m = 0; m < FA_END_MODES; m++) {
		fa_trial_result(ID, "abort_join", (enum fa_end_mode)m, &s[m], s[m].delayed != 0U);
		delayed += s[m].delayed;
	}

	zassert_equal(delayed, 0, "the woken joiner did not run at once in %u of %u trials",
		      delayed, 2 * CONFIG_FA_TRIALS);
}

static void *setup(void)
{
	fa_watch_init();
	fa_init(ID); /* after the IRQ setup: the IRQS line shows the spare line */
	return NULL;
}

static void teardown(void *f)
{
	fa_end(ID);
}

ZTEST_SUITE(f14, NULL, setup, NULL, NULL, teardown);
