/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * Finding P2-w: an outer irq_lock() delays a preemption past its
 * irq_unlock() (register: claude/kernel-unit/tla/findings.md,
 * configurations MCScheduler_p2_window and MCScheduler_p2_window_pendsv).
 *
 * Trace (Zephyr priorities t1 = 1, t3 = 0, both preemptible):
 *
 * 1. t3 runs and waits on o1. t1 runs.
 * 2. t1 calls irq_lock().
 * 3. t1 gives o1: t3 is ready with a higher priority, the cache is t3.
 *    z_reschedule() does not switch: the key of k_spin_lock() is the raised
 *    BASEPRI, so resched() (sched.c:368-375) is false.
 * 4. t1 calls irq_unlock(). arch_irq_unlock() writes BASEPRI and calls no
 *    kernel code (asm_inline_gcc.h:80-99). t1 keeps the CPU until the next
 *    interrupt exit.
 *
 * A thread may call k_sem_give() under an IRQ lock: it is isr-ok
 * (doc/kernel/services/interrupts.rst, "Preventing Interruptions").
 *
 * Requirement (property UnlockPreempts, ZEP-SRS-2-9, reading L1): at the
 * end of the lock, the ready thread of higher priority runs. Thus t3 must
 * run before irq_unlock() returns to t1. The first test asserts this. It
 * fails while the finding is open.
 *
 * The second test is the control for the condition of use that the
 * register proposes: k_reschedule() after the outer irq_unlock() switches
 * at once. It must pass.
 */

#include <zephyr/kernel.h>
#include <zephyr/ztest.h>

#include <findings/fa.h>
#include <findings/watch.h>

#define ID "P2-w"
#define STACK 1024

enum op {
	OP_UNLOCK,              /* irq_unlock() only */
	OP_UNLOCK_K_RESCHEDULE, /* irq_unlock(), then k_reschedule() */
};

K_THREAD_STACK_DEFINE(t1_stack, STACK);
K_THREAD_STACK_DEFINE(t3_stack, STACK);
static struct k_thread t1, t3;
static struct k_sem o1;

static struct fa_trial *trial;
static volatile bool t3_under_lock;

static void t3_entry(void *a, void *b, void *c)
{
	k_sem_take(&o1, K_FOREVER);
	fa_watch_mark();
}

static void t1_entry(void *op, void *mode, void *c)
{
	unsigned int key = irq_lock();

	k_sem_give(&o1);
	t3_under_lock = fa_watch_seen();
	irq_unlock(key);
	if ((int)(uintptr_t)op == OP_UNLOCK_K_RESCHEDULE) {
		k_reschedule();
	}
	uint32_t op_end = fa_cyc();

	fa_watch_spin((enum fa_end_mode)(uintptr_t)mode, op_end, trial);
}

static void one_trial(int op, enum fa_end_mode mode, struct fa_trial *t)
{
	trial = t;
	t3_under_lock = false;
	k_sem_init(&o1, 0, 1);
	fa_watch_arm();

	/* The test thread has priority 10: each new thread runs at once. */
	k_thread_create(&t3, t3_stack, STACK, t3_entry, NULL, NULL, NULL, 0, 0, K_NO_WAIT);
	k_thread_create(&t1, t1_stack, STACK, t1_entry, (void *)(uintptr_t)op,
			(void *)(uintptr_t)mode, NULL, 1, 0, K_NO_WAIT);

	FA_REQUIRE(ID, k_thread_join(&t1, K_SECONDS(2)) == 0, "t1 did not end");
	FA_REQUIRE(ID, k_thread_join(&t3, K_SECONDS(1)) == 0, "t3 did not end");
	FA_REQUIRE(ID, !t3_under_lock, "t3 ran under the IRQ lock");
}

static uint32_t run(const char *test, int op)
{
	struct fa_trial_stats s[FA_END_MODES];
	uint32_t delayed = 0;

	fa_run_trials(ID, test, op, one_trial, s);
	for (int m = 0; m < FA_END_MODES; m++) {
		fa_trial_result(ID, test, (enum fa_end_mode)m, &s[m], s[m].delayed != 0U);
		delayed += s[m].delayed;
	}
	return delayed;
}

ZTEST_EXPECT_FAIL(p2_w, test_1_irq_unlock_preempts);
ZTEST(p2_w, test_1_irq_unlock_preempts)
{
	uint32_t delayed = run("irq_unlock", OP_UNLOCK);

	zassert_equal(delayed, 0, "t3 did not run at irq_unlock() in %u of %u trials", delayed,
		      2 * CONFIG_FA_TRIALS);
}

ZTEST(p2_w, test_2_k_reschedule_after_irq_unlock_preempts)
{
	uint32_t delayed = run("control_k_reschedule", OP_UNLOCK_K_RESCHEDULE);

	zassert_equal(delayed, 0, "t3 did not run at k_reschedule() in %u of %u trials",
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

ZTEST_SUITE(p2_w, NULL, setup, NULL, NULL, teardown);
