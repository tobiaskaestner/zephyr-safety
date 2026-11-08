/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * Finding P7-c: an abort of another thread preempts a cooperative thread
 * (register: claude/kernel-unit/tla/findings.md, configuration
 * MCScheduler_coop_rule).
 *
 * Trace (Zephyr priorities t1 = 0, t2 = -1, t3 = -2; t2 and t3 are
 * cooperative):
 *
 * 1. t1 waits on "never" (it is the target of the abort).
 * 2. t3 waits on o1.
 * 3. t2 runs and gives o1. t3 is ready, but t2 keeps the CPU: t2 is
 *    cooperative (update_cache(0), sched.c:221).
 * 4. t2 calls k_thread_abort(t1). halt_thread() calls update_cache(1)
 *    (sched.c:914): the cache becomes t3. The abort of a thread that is
 *    not _current does not reschedule (sched.c:359).
 * 5. t2 spins. At the next interrupt exit the CPU switches to t3
 *    (exc_exit.c:58 with arch_swap, arm_m_must_switch() with USE_SWITCH).
 *
 * Requirement (property CoopKeepsCpu, ZEP-SRS-2-14): a cooperative thread
 * keeps the CPU until it yields or blocks. t2 does neither, so t3 must not
 * run while t2 spins. The test asserts this. It fails while the finding is
 * open (ZTEST_EXPECT_FAIL).
 *
 * k_thread_suspend() of another thread goes through the same
 * halt_thread() (sched.c:299, 914). The second test shows it.
 */

#include <zephyr/kernel.h>
#include <zephyr/ztest.h>

#include <findings/fa.h>
#include <findings/watch.h>

#define ID "P7-c"
#define STACK 1024

enum op {
	OP_ABORT,
	OP_SUSPEND,
};

enum tag {
	EV_T2_RUN,
	EV_T2_GAVE,
	EV_T2_OP_DONE,
	EV_T2_END,
	EV_T3_RUN,
	EV_TAGS,
};

static const char *const tag_names[EV_TAGS] = {
	"t2_run", "t2_gave", "t2_op_done", "t2_end", "t3_run",
};

K_THREAD_STACK_DEFINE(t1_stack, STACK);
K_THREAD_STACK_DEFINE(t2_stack, STACK);
K_THREAD_STACK_DEFINE(t3_stack, STACK);
static struct k_thread t1, t2, t3;
static struct k_sem o1, never;

static struct fa_trial *trial;
static bool t3_early; /* t3 ran before the operation: the trial is not valid */

static void t1_entry(void *a, void *b, void *c)
{
	k_sem_take(&never, K_FOREVER);
}

static void t3_entry(void *a, void *b, void *c)
{
	k_sem_take(&o1, K_FOREVER);
	fa_watch_mark();
	fa_ev(EV_T3_RUN, 0);
}

static void t2_entry(void *op, void *mode, void *c)
{
	fa_ev(EV_T2_RUN, 0);
	k_sem_give(&o1);
	fa_ev(EV_T2_GAVE, 0);
	t3_early = fa_watch_seen();

	if ((int)(uintptr_t)op == OP_ABORT) {
		k_thread_abort(&t1);
	} else {
		k_thread_suspend(&t1);
	}
	uint32_t op_end = fa_cyc();

	fa_ev(EV_T2_OP_DONE, 0);
	fa_watch_spin((enum fa_end_mode)(uintptr_t)mode, op_end, trial);
	fa_ev(EV_T2_END, 0);
}

static void one_trial(int op, enum fa_end_mode mode, struct fa_trial *t)
{
	trial = t;
	t3_early = false;
	k_sem_init(&o1, 0, 1);
	k_sem_init(&never, 0, 1);
	fa_ev_clear();
	fa_watch_arm();

	/* The test thread has priority 10: each new thread runs at once. */
	k_thread_create(&t1, t1_stack, STACK, t1_entry, NULL, NULL, NULL, 0, 0, K_NO_WAIT);
	k_thread_create(&t3, t3_stack, STACK, t3_entry, NULL, NULL, NULL, -2, 0, K_NO_WAIT);
	k_thread_create(&t2, t2_stack, STACK, t2_entry, (void *)(uintptr_t)op,
			(void *)(uintptr_t)mode, NULL, -1, 0, K_NO_WAIT);

	FA_REQUIRE(ID, k_thread_join(&t2, K_SECONDS(2)) == 0, "t2 did not end");
	FA_REQUIRE(ID, k_thread_join(&t3, K_SECONDS(1)) == 0, "t3 did not end");
	if (op == OP_SUSPEND) {
		k_thread_abort(&t1);
	}
	FA_REQUIRE(ID, k_thread_join(&t1, K_SECONDS(1)) == 0, "t1 did not end");
	FA_REQUIRE(ID, !t3_early, "t3 ran before the operation");
}

static void check(const char *test, int op)
{
	struct fa_trial_stats s[FA_END_MODES];
	uint32_t ran_during_spin = 0;

	fa_run_trials(ID, test, op, one_trial, s);
	fa_ev_dump(ID, tag_names, EV_TAGS);

	for (int m = 0; m < FA_END_MODES; m++) {
		/* t3 ran before t2 blocked or yielded: in the call, or in the spin. */
		uint32_t ran = s[m].cause_n[FA_CAUSE_IN_CALL] + s[m].switched;

		fa_trial_result(ID, test, (enum fa_end_mode)m, &s[m], ran != 0U);
		ran_during_spin += ran;
	}

	zassert_equal(ran_during_spin, 0,
		      "the cooperative thread lost the CPU in %u of %u trials", ran_during_spin,
		      2 * CONFIG_FA_TRIALS);
}

ZTEST_EXPECT_FAIL(p7_c, test_abort_of_other_thread_keeps_coop_on_cpu);
ZTEST(p7_c, test_abort_of_other_thread_keeps_coop_on_cpu)
{
	check("abort", OP_ABORT);
}

ZTEST_EXPECT_FAIL(p7_c, test_suspend_of_other_thread_keeps_coop_on_cpu);
ZTEST(p7_c, test_suspend_of_other_thread_keeps_coop_on_cpu)
{
	check("suspend", OP_SUSPEND);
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

ZTEST_SUITE(p7_c, NULL, setup, NULL, NULL, teardown);
