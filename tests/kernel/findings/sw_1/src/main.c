/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * Finding SW-1: with arch_swap(), an ISR before PendSV gives the CPU back to
 * a cooperative waiter (register: claude/kernel-unit/tla/findings.md,
 * configuration MCScheduler_gap_coop_pendsv; control MCScheduler_gap_coop).
 *
 * Trace (Zephyr priorities t1 = 0, t2 = -1, t3 = -2; t2 and t3 are
 * cooperative):
 *
 * 1. t3 waits on o1.
 * 2. t2 runs.
 * 3. t2 waits on o1. arch_swap() sets PendSV pending and unlocks the
 *    interrupts (arch/arm/include/cortex_m/kernel_arch_func.h:87-103).
 * 4. Before PendSV runs (PendSV has the lowest priority), an ISR wakes both
 *    waiters of o1: first t3, then t2. At the wake of t2, update_cache(0)
 *    keeps the cache at _current = t2: t2 is ready and cooperative
 *    (should_preempt(), kthread.h:242-277).
 * 5. PendSV switches to the cache: t2 again. t3 (higher priority, ready)
 *    does not run.
 *
 * With CONFIG_USE_SWITCH=y, do_swap() switches in step 3 at once, and the
 * ISR runs in the next thread. The model predicts no violation there.
 *
 * Requirement (property BlockedLosesCpu, ZEP-SRS-2-12, ZEP-SRS-2-14): a
 * cooperative thread that blocked loses the CPU; the next decision selects
 * the ready thread of highest priority. Thus t3 runs before t2 continues.
 * The tests assert this. With CONFIG_USE_SWITCH=n they fail while the
 * finding is open (ZTEST_EXPECT_FAIL). With CONFIG_USE_SWITCH=y they must
 * pass.
 *
 * Three tests:
 *
 * 1. Forced with an IRQ lock: t2 calls irq_lock(), sets the spare line
 *    pending and calls k_sem_take(K_FOREVER). The spare ISR runs at the
 *    unlock in arch_swap(), before PendSV. NOTE: at 770fdef1567 the
 *    documentation forbids a context switch while a thread holds the IRQ
 *    lock (include/zephyr/irq.h:259-262, interrupts.rst:139-141). The test
 *    therefore only shows the mechanism of the gap. Tests 2 and 3 use no
 *    IRQ lock.
 * 2. Forced by a timer sweep (legal code): the timer interrupt comes at a
 *    set offset after t2 starts k_sem_take(). A sweep of the offset finds
 *    the window in which the ISR lands in the gap. Its width is the
 *    critical section that the race of test 3 must hit.
 * 3. Natural race: no forced interrupt. t1 gives b at a high rate, t2 takes
 *    b in a loop. A periodic timer interrupt (period with jitter) gives a
 *    (t3 waits on it) and b. A hit is a wake of t2 by the ISR, after which
 *    t2 runs again while t3 (higher, ready) has not run.
 */

#include <string.h>

#include <zephyr/kernel.h>
#include <zephyr/fatal.h>
#include <zephyr/irq.h>
#include <zephyr/ztest.h>
#include <cmsis_core.h>

#include <findings/fa.h>
#ifdef CONFIG_FA_RACE
#include <findings/race.h>
#endif

#define ID "SW-1"
#define STACK 1024

K_THREAD_STACK_DEFINE(t1_stack, STACK);
K_THREAD_STACK_DEFINE(t2_stack, STACK);
K_THREAD_STACK_DEFINE(t3_stack, STACK);
static struct k_thread t1, t2, t3;

/* ------------------------------------------------------------------------ */
/* Test 1: forced with an IRQ lock                                          */
/* ------------------------------------------------------------------------ */

enum tag {
	EV_T1_RUN,
	EV_T2_RUN,
	EV_T2_TAKE,
	EV_T2_BACK,
	EV_T3_RUN,
	EV_ISR,
	EV_TAGS,
};

static const char *const tag_names[EV_TAGS] = {"t1_run", "t2_run",  "t2_take",
					       "t2_back", "t3_run", "isr"};

static struct k_sem o1;

static void spare_isr(const void *arg)
{
	ARG_UNUSED(arg);
	fa_ev(EV_ISR, 0);
	k_sem_give(&o1); /* wakes t3, the first waiter (higher priority) */
	k_sem_give(&o1); /* wakes t2 */
}

static void f_t1_entry(void *a, void *b, void *c)
{
	fa_ev(EV_T1_RUN, 0);
}

static void f_t3_entry(void *a, void *b, void *c)
{
	k_sem_take(&o1, K_FOREVER);
	fa_ev(EV_T3_RUN, 0);
}

static void f_t2_entry(void *a, void *b, void *c)
{
	fa_ev(EV_T2_RUN, 0);

	unsigned int key = irq_lock();

	NVIC_SetPendingIRQ(FA_SPARE_IRQ);
	fa_ev(EV_T2_TAKE, 0);
	(void)k_sem_take(&o1, K_FOREVER);
	fa_ev(EV_T2_BACK, 0);
	irq_unlock(key);
}

ZTEST(sw_1, test_1_forced_irq_lock_blocked_coop_loses_cpu)
{
	k_sem_init(&o1, 0, 2);
	fa_ev_clear();

	/* The test thread has priority 10: t3 runs at once and waits. */
	k_thread_create(&t3, t3_stack, STACK, f_t3_entry, NULL, NULL, NULL, -2, 0, K_NO_WAIT);

	/* t1 and t2 become ready together; t2 (the higher) runs first. */
	k_sched_lock();
	k_thread_create(&t1, t1_stack, STACK, f_t1_entry, NULL, NULL, NULL, 0, 0, K_NO_WAIT);
	k_thread_create(&t2, t2_stack, STACK, f_t2_entry, NULL, NULL, NULL, -1, 0, K_NO_WAIT);
	k_sched_unlock();

	FA_REQUIRE(ID, k_thread_join(&t2, K_SECONDS(1)) == 0, "t2 did not end");
	FA_REQUIRE(ID, k_thread_join(&t3, K_SECONDS(1)) == 0, "t3 did not end");
	FA_REQUIRE(ID, k_thread_join(&t1, K_SECONDS(1)) == 0, "t1 did not end");
	fa_ev_dump(ID, tag_names, EV_TAGS);

	int take = fa_ev_index(EV_T2_TAKE);
	int isr = fa_ev_index(EV_ISR);
	int back = fa_ev_index(EV_T2_BACK);
	int r3 = fa_ev_index(EV_T3_RUN);

	FA_REQUIRE(ID, take >= 0 && isr > take && back > isr && r3 >= 0, "event order");

	bool gap = (r3 > back);

	fa_result(ID, gap, "test=forced_irq_lock t3_ran_before_t2_back=%d order=%s", r3 < back,
		  fa_ev_order(tag_names, EV_TAGS));

	zassert_true(r3 < back, "t2 continued after its block while t3 (higher) was ready");
}

#ifndef CONFIG_USE_SWITCH
ZTEST_EXPECT_FAIL(sw_1, test_1_forced_irq_lock_blocked_coop_loses_cpu);
#endif

/* ------------------------------------------------------------------------ */
/* Tests 2 and 3: the timer interrupt (race harness)                        */
/* ------------------------------------------------------------------------ */

#ifdef CONFIG_FA_RACE

#define SWEEP_FROM 0U    /* offsets in timer cycles (core clock) */
#define SWEEP_TO   4000U
#define SWEEP_STEP 2U
#define SWEEP_REPS 4U
#define SWEEP_OFFSET(trial) (SWEEP_FROM + ((trial) / SWEEP_REPS) * SWEEP_STEP)

static struct k_sem a, b;     /* t3 waits on a; t2 waits on b */
static volatile bool stop;
static volatile uint32_t isr_seq;    /* number of ISRs that gave a */
static volatile uint32_t woke_b_seq; /* the last ISR that woke t2 from b */
static volatile uint32_t t3_runs;    /* number of takes of a by t3 */
static volatile bool hit_pending;    /* t2 counted a hit, t3 has not run yet */
static bool race_mode;               /* test 3 (else test 2) */

static uint32_t window_cyc;  /* test 2: width of the window */
static uint32_t window_from; /* test 2: first offset with a hit */
static uint32_t window_to;   /* test 2: last offset with a hit */

/*
 * Diagnostic: the process stack pointer of the interrupted thread at each
 * timer ISR (PSP, CMSIS __get_PSP()). A stack that grows from one ISR to
 * the next with no change of the code path shows a leak.
 */
struct psp_rec {
	const struct k_thread *thread;
	uint32_t first;
	uint32_t min;
	uint32_t last;
	uint32_t n;
};

#define PSP_THREADS 6
#define PSP_RING    32

static struct psp_rec psp_recs[PSP_THREADS];
static struct {
	uint32_t seq;
	uint32_t psp;
	const struct k_thread *thread;
} psp_ring[PSP_RING];

static void psp_sample(uint32_t seq)
{
	const struct k_thread *cur = k_current_get();
	uint32_t psp = __get_PSP();

	psp_ring[seq % PSP_RING].seq = seq;
	psp_ring[seq % PSP_RING].psp = psp;
	psp_ring[seq % PSP_RING].thread = cur;
	for (int i = 0; i < PSP_THREADS; i++) {
		struct psp_rec *r = &psp_recs[i];

		if (r->thread == NULL) {
			r->thread = cur;
			r->first = psp;
			r->min = psp;
		}
		if (r->thread == cur) {
			r->min = MIN(r->min, psp);
			r->last = psp;
			r->n++;
			return;
		}
	}
}

static void psp_dump(void)
{
	for (int i = 0; i < PSP_THREADS && psp_recs[i].thread != NULL; i++) {
		struct psp_rec *r = &psp_recs[i];

		printk("FA-PSP %s thread=%p isrs=%u first=0x%08x min=0x%08x last=0x%08x "
		       "growth=%d\n", ID, r->thread, r->n, r->first, r->min, r->last,
		       (int)(r->first - r->min));
	}
	for (int i = 0; i < PSP_RING; i++) {
		if (psp_ring[i].thread != NULL) {
			printk("FA-PSP-RING %s seq=%u thread=%p psp=0x%08x\n", ID, psp_ring[i].seq,
			       psp_ring[i].thread, psp_ring[i].psp);
		}
	}
}

/*
 * Diagnostic: the context of the first sweep ISR at each offset. who: the
 * interrupted thread (t2, t3, or another thread). pendsv: PendSV is pending.
 * act: the active system exceptions (SHCSR: SVCall, PendSV, SysTick) and
 * whether the ISR returns to the thread base level (ICSR.RETTOBASE).
 */
struct sweep_ctx {
	uint8_t seen;
	uint8_t who;
	uint8_t pendsv;
	uint8_t act;
};

static struct sweep_ctx sweep_ctx[(SWEEP_TO - SWEEP_FROM) / SWEEP_STEP];
static volatile int sweep_idx = -1;

static void ctx_sample(void)
{
	int i = sweep_idx;

	if (i < 0 || i >= (int)ARRAY_SIZE(sweep_ctx) || sweep_ctx[i].seen) {
		return;
	}
	const struct k_thread *cur = k_current_get();
	uint32_t shcsr = SCB->SHCSR;
	uint32_t icsr = SCB->ICSR;

	sweep_ctx[i].seen = 1;
	sweep_ctx[i].who = (cur == &t2) ? 2 : (cur == &t3) ? 3 : 0;
	sweep_ctx[i].pendsv = (icsr & SCB_ICSR_PENDSVSET_Msk) != 0U;
	sweep_ctx[i].act = ((shcsr & SCB_SHCSR_SVCALLACT_Msk) ? 1 : 0) |
			   ((shcsr & SCB_SHCSR_PENDSVACT_Msk) ? 2 : 0) |
			   ((shcsr & SCB_SHCSR_SYSTICKACT_Msk) ? 4 : 0) |
			   ((icsr & SCB_ICSR_RETTOBASE_Msk) ? 8 : 0);
}

static void tim_fn(void)
{
	if (!race_mode) {
		psp_sample(isr_seq);
		ctx_sample();
	}
	if (race_mode) {
		fa_race_isr();
		if (fa_race_done()) {
			stop = true;
		}
	}
	isr_seq++;
	k_sem_give(&a);

	unsigned int before = k_sem_count_get(&b);

	k_sem_give(&b);
	/* The count does not change if the give woke a waiter (t2). */
	if (k_sem_count_get(&b) == before) {
		woke_b_seq = isr_seq;
	}
}

static void r_t3_entry(void *p1, void *p2, void *p3)
{
	while (true) {
		k_sem_take(&a, K_FOREVER);
		if (stop) {
			return;
		}
		uint32_t wait = fa_cyc() - fa_race_isr_cyc();

		t3_runs++;
		if (race_mode) {
			fa_race_wait(wait, hit_pending);
		}
		hit_pending = false;
	}
}

/* Check after a wake of t2: did the ISR wake t2 while t3 had not run? */
static bool check_hit(uint32_t *handled)
{
	uint32_t s = woke_b_seq;

	if (s == *handled) {
		return false; /* t2 was not woken by an ISR (or not by a new one) */
	}
	*handled = s;
	return t3_runs < s;
}

/* Test 2: the sweep. t2 arms the timer and takes b. */

static uint32_t sweep_hits[(SWEEP_TO - SWEEP_FROM) / SWEEP_STEP];
static volatile uint32_t sweep_iter; /* trials of the sweep so far (for a fatal error) */

static void s_t2_entry(void *p1, void *p2, void *p3)
{
	uint32_t handled = woke_b_seq;

	for (uint32_t d = SWEEP_FROM, i = 0; d < SWEEP_TO; d += SWEEP_STEP, i++) {
		for (uint32_t r = 0; r < SWEEP_REPS; r++) {
			uint32_t seq0 = isr_seq;

			sweep_iter++;
			sweep_idx = (int)i;
			fa_tim_once(fa_tim_now() + d);
			k_sem_take(&b, K_FOREVER);
			if (check_hit(&handled)) {
				sweep_hits[i]++;
			}
			/* Wait for the ISR, then let t3 run and wait again. */
			while (isr_seq == seq0) {
			}
			k_yield();
			/* An ISR before the take left b at 1: take it back. */
			(void)k_sem_take(&b, K_NO_WAIT);
			/*
			 * Let the lower threads run once. With
			 * CONFIG_USE_SWITCH=y, a thread that is switched in
			 * while the ISR is pending is interrupted in its
			 * restore sequence. If it never runs on, each trial
			 * leaves its restore frame on its stack (see the
			 * PSP lines; first board runs 2026-10-29).
			 */
			if (CONFIG_FA_SW1_SWEEP_SLEEP_US > 0) {
				k_usleep(CONFIG_FA_SW1_SWEEP_SLEEP_US);
			}
		}
	}
}

ZTEST(sw_1, test_2_forced_timer_sweep_blocked_coop_loses_cpu)
{
	uint32_t total = 0, offsets = 0, all = 0;

	race_mode = false;
	stop = false;
	sweep_iter = 0;
	isr_seq = 0;
	woke_b_seq = 0;
	t3_runs = 0;
	memset(sweep_hits, 0, sizeof(sweep_hits));
	memset(sweep_ctx, 0, sizeof(sweep_ctx));
	k_sem_init(&a, 0, K_SEM_MAX_LIMIT);
	k_sem_init(&b, 0, K_SEM_MAX_LIMIT);

	k_thread_create(&t3, t3_stack, STACK, r_t3_entry, NULL, NULL, NULL, -2, 0, K_NO_WAIT);
	k_thread_create(&t2, t2_stack, STACK, s_t2_entry, NULL, NULL, NULL, -1, 0, K_NO_WAIT);
	FA_REQUIRE(ID, k_thread_join(&t2, K_SECONDS(30)) == 0, "the sweep did not end");
	stop = true;
	k_sem_give(&a);
	FA_REQUIRE(ID, k_thread_join(&t3, K_SECONDS(1)) == 0, "t3 did not end");

	psp_dump();
	sweep_idx = -1;
	/* The contexts as runs of equal values. */
	for (uint32_t i = 0, j; i < ARRAY_SIZE(sweep_ctx); i = j) {
		struct sweep_ctx c = sweep_ctx[i];
		bool h = sweep_hits[i] != 0U;

		for (j = i + 1; j < ARRAY_SIZE(sweep_ctx); j++) {
			struct sweep_ctx n = sweep_ctx[j];

			if (n.who != c.who || n.pendsv != c.pendsv || n.act != c.act ||
			    (sweep_hits[j] != 0U) != h) {
				break;
			}
		}
		printk("FA-SWEEP-CTX %s offset_cyc=%u-%u who=%s pendsv=%u svc_act=%u "
		       "pendsv_act=%u systick_act=%u rettobase=%u hit=%d\n", ID,
		       SWEEP_OFFSET(i * SWEEP_REPS), SWEEP_OFFSET((j - 1) * SWEEP_REPS),
		       (c.who == 2) ? "t2" : (c.who == 3) ? "t3" : "other", c.pendsv, c.act & 1U,
		       (c.act >> 1) & 1U, (c.act >> 2) & 1U, (c.act >> 3) & 1U, h);
	}
	window_from = 0;
	window_to = 0;
	for (uint32_t i = 0; i < ARRAY_SIZE(sweep_hits); i++) {
		uint32_t d = SWEEP_FROM + i * SWEEP_STEP;

		all += SWEEP_REPS;
		if (sweep_hits[i] == 0U) {
			continue;
		}
		if (offsets == 0U) {
			window_from = d;
		}
		window_to = d;
		offsets++;
		total += sweep_hits[i];
		printk("FA-SWEEP %s offset_cyc=%u hits=%u/%u\n", ID, d, sweep_hits[i], SWEEP_REPS);
	}
	/* Width: the offsets with a hit, weighted by the fraction of hits. */
	window_cyc = (total * SWEEP_STEP) / SWEEP_REPS;

	fa_result(ID, total != 0U,
		  "test=forced_timer_sweep hits=%u trials=%u offsets_with_hit=%u "
		  "window_from_cyc=%u window_to_cyc=%u window_cyc=%u window_us=%u step_cyc=%u "
		  "reps=%u",
		  total, all, offsets, window_from, window_to, window_cyc,
		  fa_cyc_to_us(window_cyc), SWEEP_STEP, SWEEP_REPS);

	zassert_equal(total, 0, "t2 continued after its block while t3 was ready (%u hits)",
		      total);
}

#ifndef CONFIG_USE_SWITCH
ZTEST_EXPECT_FAIL(sw_1, test_2_forced_timer_sweep_blocked_coop_loses_cpu);
#endif

/* Test 3: the natural race. */

/* Loops of the calibration: about 0.3 s without work, 10 s with 1 ms of work. */
#define CAL_LOOPS (CONFIG_FA_RACE_WORK_CYC > 0 ? 10000U : 100000U)

static uint32_t loop_cyc_cal; /* loop period of t2 without the timer */

static void r_t1_entry(void *p1, void *p2, void *p3)
{
	while (!stop) {
		k_sem_give(&b);
	}
}

static void r_t2_entry(void *p1, void *p2, void *p3)
{
	uint32_t handled;

	/* Phase 1: the loop period without the timer (for the estimate). */
	uint32_t c0 = fa_cyc();

	for (uint32_t i = 0; i < CAL_LOOPS; i++) {
		k_sem_take(&b, K_FOREVER);
		if (CONFIG_FA_RACE_WORK_CYC > 0) {
			uint32_t t0 = fa_cyc();

			while (fa_cyc() - t0 < CONFIG_FA_RACE_WORK_CYC) {
			}
		}
	}
	loop_cyc_cal = (fa_cyc() - c0) / CAL_LOOPS;

	/*
	 * The estimate: an ISR at a uniform phase lands in the window with the
	 * probability window / loop period. Each ISR then gives a hit.
	 */
	uint64_t isr_per_h = 3600ULL * 1000000ULL / CONFIG_FA_RACE_PERIOD_US;
	uint64_t est_per_h = (loop_cyc_cal != 0U) ?
				     isr_per_h * window_cyc / loop_cyc_cal : 0U;

	fa_info(ID, "test=natural_race estimate window_cyc=%u loop_cyc=%u isr_per_h=%llu "
		"predicted_rate_per_h=%llu", window_cyc, loop_cyc_cal,
		(unsigned long long)isr_per_h, (unsigned long long)est_per_h);

	/* Phase 2: the race. */
	handled = woke_b_seq;
	fa_race_start(ID);
	while (true) {
		k_sem_take(&b, K_FOREVER);
		if (stop) {
			return;
		}
		if (check_hit(&handled)) {
			hit_pending = true;
			fa_race_hit();
		}
		if (CONFIG_FA_RACE_WORK_CYC > 0) {
			uint32_t t0 = fa_cyc();

			while (fa_cyc() - t0 < CONFIG_FA_RACE_WORK_CYC) {
			}
		}
		fa_race_loop();
		if (fa_race_done()) {
			stop = true;
			return;
		}
	}
}

ZTEST(sw_1, test_3_natural_race_blocked_coop_loses_cpu)
{
	struct fa_race_stats st;

	if (CONFIG_FA_RACE_LIMIT_S == 0) {
		ztest_test_skip();
	}

	race_mode = true;
	stop = false;
	isr_seq = 0;
	woke_b_seq = 0;
	t3_runs = 0;
	hit_pending = false;
	k_sem_init(&a, 0, K_SEM_MAX_LIMIT);
	k_sem_init(&b, 0, K_SEM_MAX_LIMIT);

	/*
	 * t3 waits on a. t2 runs at once and waits on b. t1 gives b in a
	 * loop. The three threads starve the test thread until the stop.
	 */
	k_thread_create(&t3, t3_stack, STACK, r_t3_entry, NULL, NULL, NULL, -2, 0, K_NO_WAIT);
	k_thread_create(&t2, t2_stack, STACK, r_t2_entry, NULL, NULL, NULL, -1, 0, K_NO_WAIT);
	k_thread_create(&t1, t1_stack, STACK, r_t1_entry, NULL, NULL, NULL, 0, 0, K_NO_WAIT);

	FA_REQUIRE(ID, k_thread_join(&t2, K_FOREVER) == 0, "t2 did not end");
	fa_race_stop(&st);
	stop = true;
	k_sem_give(&a);
	FA_REQUIRE(ID, k_thread_join(&t1, K_SECONDS(1)) == 0, "t1 did not end");
	FA_REQUIRE(ID, k_thread_join(&t3, K_SECONDS(1)) == 0, "t3 did not end");

	fa_race_report(ID, &st);
	fa_result(ID, st.hits != 0U, "test=natural_race hits=%u elapsed_ms=%u", st.hits,
		  st.elapsed_ms);

	zassert_equal(st.hits, 0, "t2 continued after its block while t3 was ready (%u hits)",
		      st.hits);
}

#if !defined(CONFIG_USE_SWITCH) && (CONFIG_FA_RACE_LIMIT_S > 0)
ZTEST_EXPECT_FAIL(sw_1, test_3_natural_race_blocked_coop_loses_cpu);
#endif

#endif /* CONFIG_FA_RACE */

/* The free stack of the threads after each test (CONFIG_INIT_STACKS). */
static void stack_report(const char *label, const struct k_thread *thread)
{
	size_t unused = 0;

	if (k_thread_stack_space_get(thread, &unused) == 0) {
		fa_info(ID, "stack thread=%s unused=%u", label, (unsigned int)unused);
	}
}

static void after(void *f)
{
	ARG_UNUSED(f);
	stack_report("ztest", k_current_get());
	stack_report("t2", &t2);
	stack_report("t3", &t3);
}

/* A fatal error ends the app with a clear line (and the sweep position). */
void k_sys_fatal_error_handler(unsigned int reason, const struct arch_esf *esf)
{
	ARG_UNUSED(esf);
#ifdef CONFIG_FA_RACE
	uint32_t iter = sweep_iter;
	uint32_t off = (iter == 0U) ? 0U : SWEEP_OFFSET(iter - 1U);

	psp_dump();
#else
	uint32_t iter = 0;
	uint32_t off = 0;
#endif
	printk("FINDING %s: INVALID test=fatal reason=%u thread=%p sweep_iter=%u "
	       "sweep_offset_cyc=%u\n", ID, reason, k_current_get(), iter, off);
	fa_end(ID);
	k_fatal_halt(reason);
}

static void *setup(void)
{
	IRQ_CONNECT(FA_SPARE_IRQ, FA_SPARE_PRIO, spare_isr, NULL, 0);
	irq_enable(FA_SPARE_IRQ);
#ifdef CONFIG_FA_RACE
	fa_tim_init(tim_fn);
#endif
	fa_init(ID); /* after the IRQ setup: the IRQS line shows the lines */
	return NULL;
}

static void teardown(void *f)
{
	fa_end(ID);
}

ZTEST_SUITE(sw_1, NULL, setup, NULL, after, teardown);
