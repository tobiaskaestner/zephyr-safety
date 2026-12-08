/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * Finding TS-1: a per-thread time slice gives the CPU away from a thread
 * that must keep it (register: claude/kernel-unit/tla/findings.md, section
 * TS-1; code at Zephyr 770fdef1567).
 *
 * Code path: k_thread_time_slice_set() sets the slice of any thread.
 * z_time_slice_size() returns that slice before it checks that the thread is
 * preemptible (kernel/timeslicing.c). At the end of the slice, z_time_slice()
 * calls the callback, then move_current_to_end_of_prio_q(), which calls
 * update_cache(1). A ready thread of the same priority then becomes the
 * cache. The switch comes at the exit of the timer interrupt.
 *
 * Part 1: a cooperative thread (test_coop_slice_keeps_coop_on_cpu).
 * Zephyr priorities: ta and tb are -1 (cooperative, the same).
 * - The test thread locks the scheduler, creates ta, then tb, sets the slice
 *   of ta (SLICE_TICKS), and unlocks. ta is the head of the run queue, so ta
 *   runs first.
 * - ta spins with interrupts on, up to SPIN_LIMIT_US. tb is ready.
 * - Rule (docs, "Cooperative Time Slicing"): a cooperative thread keeps the
 *   CPU until it makes itself unready. So tb must not run while ta spins.
 *
 * Part 2: a preemptible thread in k_sched_lock() (test_sched_lock_slice_keeps_cpu).
 * Zephyr priorities: tp and tq are 5 (preemptible, the same).
 * - The test thread locks the scheduler, creates tp, then tq, sets the slice
 *   of tp, and unlocks. tp runs first.
 * - tp locks the scheduler itself and spins with interrupts on, up to
 *   SPIN_LIMIT_US. tq is ready.
 * - Rule: a thread that holds the scheduler lock keeps the CPU until it
 *   calls k_sched_unlock(). So tq must not run before that call.
 *
 * Each test runs TRIALS trials. A trial prints one FA-TRIAL line (the
 * callback count, the slice ticks, the time of the other thread's first
 * action after the spin started, and whether that action came during the
 * spin) and the FA-EV events of the trial. A trial with no slice expiry is
 * INVALID (FA_REQUIRE). Both tests are marked ZTEST_EXPECT_FAIL() while the
 * finding is open.
 */

#include <zephyr/kernel.h>
#include <zephyr/ztest.h>

#include <findings/fa.h>

#define ID "TS-1"
#define STACK 1024
#define TRIALS 5
#define SLICE_TICKS 5
#define SPIN_LIMIT_US 50000
#define JOIN_TIMEOUT K_SECONDS(2)

enum tag {
	EV_TA_RUN,
	EV_TA_SPIN_START,
	EV_TA_SPIN_END,
	EV_TA_END,
	EV_TB_RUN,
	EV_TB_END,
	EV_TP_RUN,
	EV_TP_LOCK,
	EV_TP_UNLOCK,
	EV_TP_END,
	EV_TQ_RUN,
	EV_TQ_END,
	EV_TAGS,
};

static const char *const tag_names[EV_TAGS] = {
	"ta_run", "ta_spin_start", "ta_spin_end", "ta_end", "tb_run", "tb_end",
	"tp_run", "tp_lock", "tp_unlock", "tp_end", "tq_run", "tq_end",
};

K_THREAD_STACK_DEFINE(ta_stack, STACK);
K_THREAD_STACK_DEFINE(tb_stack, STACK);
K_THREAD_STACK_DEFINE(tp_stack, STACK);
K_THREAD_STACK_DEFINE(tq_stack, STACK);
static struct k_thread ta, tb, tp, tq;

/*
 * State of a trial. The slice callback runs in the timer interrupt, so the
 * fields that it and the threads change are volatile.
 */
static volatile uint32_t cb_count;     /* calls of the slice callback */
static volatile bool spinning;         /* the sliced or locked thread is in its spin */
static volatile bool other_ran;        /* the other thread has run */
static volatile bool other_in_spin;    /* the other thread ran while the spin was on */
static volatile uint32_t other_cyc;    /* DWT cycles of the first action of the other thread */
static volatile uint32_t spin_cyc;     /* DWT cycles at the start of the spin */
static volatile uint32_t spin_end_cyc; /* DWT cycles at the end of the spin */

struct trial {
	uint32_t cb;
	uint32_t spin_us;
	uint32_t other_us; /* from the start of the spin to the first action of the other thread */
	bool during;       /* the other thread ran during the spin */
};

/* The callback of the slice of the sliced thread. It only counts the calls. */
static void slice_cb(struct k_thread *thread, void *data)
{
	ARG_UNUSED(thread);
	ARG_UNUSED(data);

	cb_count++;
}

/* Spin with interrupts on, until the other thread has run or the limit is over. */
static void spin_from(uint32_t start)
{
	const uint32_t limit = fa_us_to_cyc(SPIN_LIMIT_US);

	while (!other_ran && (fa_cyc() - start) < limit) {
		/* spin: the timer interrupt of the slice runs in here */
	}
	spin_end_cyc = fa_cyc();
}

static void ta_entry(void *a, void *b, void *c)
{
	ARG_UNUSED(a);
	ARG_UNUSED(b);
	ARG_UNUSED(c);

	fa_ev(EV_TA_RUN, 0);
	spin_cyc = fa_cyc();
	spinning = true;
	fa_ev(EV_TA_SPIN_START, 0);
	spin_from(spin_cyc);
	spinning = false;
	fa_ev(EV_TA_SPIN_END, 0);
	fa_ev(EV_TA_END, 0);
}

static void tb_entry(void *a, void *b, void *c)
{
	ARG_UNUSED(a);
	ARG_UNUSED(b);
	ARG_UNUSED(c);

	other_cyc = fa_cyc();
	other_in_spin = spinning;
	other_ran = true;
	fa_ev(EV_TB_RUN, 0);
	fa_ev(EV_TB_END, 0);
}

static void tp_entry(void *a, void *b, void *c)
{
	ARG_UNUSED(a);
	ARG_UNUSED(b);
	ARG_UNUSED(c);

	fa_ev(EV_TP_RUN, 0);
	k_sched_lock();
	spin_cyc = fa_cyc();
	spinning = true;
	fa_ev(EV_TP_LOCK, 0);
	spin_from(spin_cyc);
	spinning = false;
	fa_ev(EV_TP_UNLOCK, 0);
	k_sched_unlock();
	fa_ev(EV_TP_END, 0);
}

static void tq_entry(void *a, void *b, void *c)
{
	ARG_UNUSED(a);
	ARG_UNUSED(b);
	ARG_UNUSED(c);

	other_cyc = fa_cyc();
	other_in_spin = spinning;
	other_ran = true;
	fa_ev(EV_TQ_RUN, 0);
	fa_ev(EV_TQ_END, 0);
}

static void trial_begin(void)
{
	cb_count = 0;
	spinning = false;
	other_ran = false;
	other_in_spin = false;
	other_cyc = 0;
	spin_cyc = 0;
	spin_end_cyc = 0;
	fa_ev_clear();
}

static void trial_fill(struct trial *t)
{
	t->cb = cb_count;
	t->spin_us = fa_cyc_to_us(spin_end_cyc - spin_cyc);
	t->other_us = fa_cyc_to_us(other_cyc - spin_cyc);
	t->during = other_in_spin;
}

/* Part 1: ta (sliced, cooperative) spins, tb (cooperative, ready) waits. */
static void trial_coop(struct trial *t)
{
	trial_begin();

	/* The lock keeps ta and tb from running until both exist. ta is first in the queue. */
	k_sched_lock();
	k_thread_create(&ta, ta_stack, STACK, ta_entry, NULL, NULL, NULL, -1, 0, K_NO_WAIT);
	k_thread_create(&tb, tb_stack, STACK, tb_entry, NULL, NULL, NULL, -1, 0, K_NO_WAIT);
	k_thread_time_slice_set(&ta, SLICE_TICKS, slice_cb, NULL);
	k_sched_unlock();

	FA_REQUIRE(ID, k_thread_join(&ta, JOIN_TIMEOUT) == 0, "ta did not end");
	FA_REQUIRE(ID, k_thread_join(&tb, JOIN_TIMEOUT) == 0, "tb did not end");
	trial_fill(t);
}

/* Part 2: tp (sliced, preemptible, locks the scheduler) spins, tq (ready, same priority) waits. */
static void trial_locked(struct trial *t)
{
	trial_begin();

	k_sched_lock();
	k_thread_create(&tp, tp_stack, STACK, tp_entry, NULL, NULL, NULL, 5, 0, K_NO_WAIT);
	k_thread_create(&tq, tq_stack, STACK, tq_entry, NULL, NULL, NULL, 5, 0, K_NO_WAIT);
	k_thread_time_slice_set(&tp, SLICE_TICKS, slice_cb, NULL);
	k_sched_unlock();

	FA_REQUIRE(ID, k_thread_join(&tp, JOIN_TIMEOUT) == 0, "tp did not end");
	FA_REQUIRE(ID, k_thread_join(&tq, JOIN_TIMEOUT) == 0, "tq did not end");
	trial_fill(t);
}

static void print_trial(const char *test, int i, const struct trial *t)
{
	printk("FA-TRIAL %s %s trial=%d slice_ticks=%d callbacks=%u spin_us=%u "
	       "other_us=%u other_in_spin=%d\n",
	       ID, test, i, SLICE_TICKS, t->cb, t->spin_us, t->other_us, t->during ? 1 : 0);
}

/*
 * Run the trials of one part. The verdict: REPRODUCED if the other thread
 * ran during the spin in at least one trial.
 */
static void run_trials(const char *test, void (*one)(struct trial *), const char *what)
{
	unsigned int during = 0;

	for (int i = 0; i < TRIALS; i++) {
		struct trial t;

		one(&t);
		print_trial(test, i, &t);
		fa_ev_dump(ID, tag_names, EV_TAGS);
		FA_REQUIRE(ID, t.cb > 0U, "no slice expiry in trial %d (test %s)", i, test);
		if (t.during) {
			during++;
		}
	}

	fa_result(ID, during > 0U, "test=%s during_spin=%u/%u slice_ticks=%d", test, during,
		  TRIALS, SLICE_TICKS);
	zassert_equal(during, 0U, "TS-1, %s: the other thread ran during the spin in %u of %u trials",
		      what, during, TRIALS);
}

/*
 * Part 1. Expected failure while the finding is open: the test asserts the
 * rule of the cooperative class.
 */
ZTEST_EXPECT_FAIL(ts_1, test_coop_slice_keeps_coop_on_cpu);
ZTEST(ts_1, test_coop_slice_keeps_coop_on_cpu)
{
	run_trials("coop", trial_coop, "cooperative thread with its own slice");
}

/*
 * Part 2. Expected failure while the finding is open: the test asserts that
 * the scheduler lock keeps the CPU.
 */
ZTEST_EXPECT_FAIL(ts_1, test_sched_lock_slice_keeps_cpu);
ZTEST(ts_1, test_sched_lock_slice_keeps_cpu)
{
	run_trials("sched_lock", trial_locked, "preemptible thread with its own slice in k_sched_lock()");
}

static void *setup(void)
{
	fa_init(ID);
	return NULL;
}

static void teardown(void *f)
{
	ARG_UNUSED(f);

	fa_end(ID);
}

ZTEST_SUITE(ts_1, NULL, setup, NULL, NULL, teardown);
