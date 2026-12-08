/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * GENERATED FILE. Do not edit.
 *
 * Unit tests of k_sem from the behaviors of the model KSem (spec/tla/kernel/KSem.tla):
 * the shortest counterexamples of the reachability probes of spec/tla/verification/mc/kernel/sem/MCKSemReach.tla.
 *
 * Model revision: 2096718 spec: tla: verification: mc: the TLC runs of the models
 * TLC: tla2tools.jar sha256 5bd7b64db99a
 * Recorded behaviors: tests/kernel/unit/sem/gen/<probe>.json
 * Command: scripts/tla/gen_ksem_tests.py convert
 * The behaviors come from: TLA2TOOLS=<tla2tools.jar> scripts/tla/gen_ksem_tests.py record
 *
 * This file is part of test_sem.c (#include in the scenarios with
 * CONFIG_KERNEL_UNIT_SEM_GEN). It uses the helpers ref_*() of test_sem.c.
 *
 * Probes not converted:
 * - Reach_AllThreadsWait: t2 waits in k_sem_take() while t1 waits: the harness has one stack,
 *   and it cannot run a second waiting caller; as a set-up, the behavior has no step left for a
 *   test to run
 */

/* The semaphore of the generated tests. */
static struct k_sem gen_sem;

/* The environment steps of the harness, on the reference fake and on the real scheduler. */
#ifdef CONFIG_KERNEL_UNIT_SEM_REAL_SCHED
static void __maybe_unused gen_env_timeout(void) { kernel_unit_contract_env_timeout(); }
static void __maybe_unused gen_env_abort(struct k_thread *t) { kernel_unit_contract_env_abort(t); }
static void __maybe_unused gen_run_isr(void (*action)(void)) { kernel_unit_contract_run_isr(action); }
static void __maybe_unused gen_timeout(void) { kernel_unit_contract_timeout(); }
static void __maybe_unused gen_abort(struct k_thread *t) { kernel_unit_contract_abort(t); }
#else
static void __maybe_unused gen_env_timeout(void) { kernel_unit_sched_ref_env_timeout(); }
static void __maybe_unused gen_env_abort(struct k_thread *t) { kernel_unit_sched_ref_env_abort(t); }
static void __maybe_unused gen_run_isr(void (*action)(void)) { kernel_unit_sched_ref_run_isr(action); }
static void __maybe_unused gen_timeout(void) { kernel_unit_sched_ref_timeout(); }
static void __maybe_unused gen_abort(struct k_thread *t) { kernel_unit_sched_ref_abort(t); }
#endif

/* The threads that the wakes since n0 selected are the expected threads, in any order. */
static void gen_assert_woken(unsigned int n0, struct k_thread **expect, size_t n)
{
	zassert_equal(n_woken - n0, n);
	for (size_t i = 0; i < n; i++) {
		bool hit = false;

		for (size_t j = n0; j < n_woken; j++) {
			hit = hit || (woken[j] == expect[i]);
		}
		zassert_true(hit);
	}
}

#if !defined(CONFIG_KERNEL_UNIT_SEM_REAL_SCHED)
static void gen_isr_gives_to_waiter_s3(void)
{
	unsigned int n0 = n_woken;

	/* step 3: i1 calls k_sem_give() and wakes t1 */
	/* The state before the step (the state after step 2). */
	zassert_equal(gen_sem.count, 0U);
	zassert_equal(gen_sem.limit, 2U);
	zassert_true(ref_is_pending(&ref_main));
	zassert_true(ref_is_ready(&ref_a));
	zassert_true(ref_is_ready(&ref_b));
	zassert_equal_ptr(_current, &ref_a);
	zassert_equal(ref_reschedules(), 0U);

	z_impl_k_sem_give(&gen_sem);
	struct k_thread *expect3[] = {&ref_main};
	gen_assert_woken(n0, expect3, ARRAY_SIZE(expect3));
	zassert_equal(ref_ret(&ref_main), 0);
	zassert_equal(gen_sem.count, 0U);
	zassert_equal(gen_sem.limit, 2U);
	zassert_true(ref_is_ready(&ref_main));
	zassert_true(ref_is_ready(&ref_a));
	zassert_true(ref_is_ready(&ref_b));
	zassert_equal_ptr(_current, &ref_a);
	zassert_equal(ref_reschedules(), 1U);
}

/**
 * @brief Generated from the probe Reach_IsrGivesToWaiter of the model: an ISR gives to a waiting thread.
 *
 * @details
 * The behavior of the model has 3 steps. ref_main is the model thread t1.
 * - 1. t1 calls k_sem_init(0, 2) returns 0
 * - 2. t1 calls k_sem_take(FOREVER)
 * - 3. i1 calls k_sem_give() and wakes t1
 * - Expected: in each step, the return value, the woken threads, the count, the thread states,
 *   the running thread and the number of calls of z_reschedule() of the model.
 *
 * @ingroup kernel_unit_sem_k_sem_give
 */
ZTEST(sem_unit, test_gen_isr_gives_to_waiter)
{
	unsigned int n0 = n_woken;

	ARG_UNUSED(n0);

	sem_prepare(&gen_sem, 0U, 0U);
	ref_install(1);
	ref_thread(&ref_a, 1);
	ref_thread(&ref_b, 1);
	env_sem = &gen_sem;

	/* step 1: t1 calls k_sem_init(0, 2) returns 0 */
	n0 = n_woken;
	zassert_equal(z_impl_k_sem_init(&gen_sem, 0U, 2U), 0);
	zassert_equal(gen_sem.count, 0U);
	zassert_equal(gen_sem.limit, 2U);
	zassert_true(ref_is_ready(&ref_main));
	zassert_true(ref_is_ready(&ref_a));
	zassert_true(ref_is_ready(&ref_b));
	zassert_equal_ptr(_current, &ref_main);
	zassert_equal(ref_reschedules(), 0U);

	/* step 2: t1 calls k_sem_take(FOREVER) */
	ref_env_isr(gen_isr_gives_to_waiter_s3);
	gen_env_abort(&ref_a);  /* completion: not a step of the model */
	gen_env_abort(&ref_b);  /* completion: not a step of the model */
	zassert_equal(z_impl_k_sem_take(&gen_sem, K_FOREVER), 0);
	zassert_equal_ptr(_current, &ref_main);
	zassert_equal(gen_sem.count, 0U);

	ref_assert_ok();
}
#endif

static void gen_isr_take_busy_s2(void)
{
	/* step 2: i1 calls k_sem_take(NO_WAIT) returns -16 */

	zassert_equal(z_impl_k_sem_take(&gen_sem, K_NO_WAIT), -EBUSY);
	zassert_equal(gen_sem.count, 0U);
	zassert_equal(gen_sem.limit, 2U);
	zassert_true(ref_is_ready(&ref_main));
	zassert_true(ref_is_ready(&ref_a));
	zassert_true(ref_is_ready(&ref_b));
	zassert_equal_ptr(_current, &ref_main);
	zassert_equal(ref_reschedules(), 0U);
}

/**
 * @brief Generated from the probe Reach_IsrTakeBusy of the model: an ISR takes with K_NO_WAIT and gets -EBUSY.
 *
 * @details
 * The behavior of the model has 2 steps. ref_main is the model thread t1.
 * - 1. t1 calls k_sem_init(0, 2) returns 0
 * - 2. i1 calls k_sem_take(NO_WAIT) returns -16
 * - Expected: in each step, the return value, the woken threads, the count, the thread states,
 *   the running thread and the number of calls of z_reschedule() of the model.
 *
 * @ingroup kernel_unit_sem_k_sem_take
 */
ZTEST(sem_unit, test_gen_isr_take_busy)
{
	unsigned int n0 = n_woken;

	ARG_UNUSED(n0);

	sem_prepare(&gen_sem, 0U, 0U);
	ref_install(1);
	ref_thread(&ref_a, 1);
	ref_thread(&ref_b, 1);
	env_sem = &gen_sem;

	/* step 1: t1 calls k_sem_init(0, 2) returns 0 */
	n0 = n_woken;
	zassert_equal(z_impl_k_sem_init(&gen_sem, 0U, 2U), 0);
	zassert_equal(gen_sem.count, 0U);
	zassert_equal(gen_sem.limit, 2U);
	zassert_true(ref_is_ready(&ref_main));
	zassert_true(ref_is_ready(&ref_a));
	zassert_true(ref_is_ready(&ref_b));
	zassert_equal_ptr(_current, &ref_main);
	zassert_equal(ref_reschedules(), 0U);

	/* step 2: i1 calls k_sem_take(NO_WAIT) returns -16 */
	gen_run_isr(gen_isr_take_busy_s2);

	ref_assert_ok();
}

/**
 * @brief Generated from the probe Reach_ResetWakesTwo of the model: a reset wakes two waiting threads.
 *
 * @details
 * The behavior of the model has 4 steps. ref_main is the model thread t3.
 * The first 3 steps are the set-up (sem_prepare(), ref_wait()).
 * - 1. t1 calls k_sem_init(0, 2) returns 0
 * - 2. t1 calls k_sem_take(FOREVER)
 * - 3. t2 calls k_sem_take(FOREVER)
 * - 4. t3 calls k_sem_reset() and wakes t1, t2
 * - Expected: in each step, the return value, the woken threads, the count, the thread states,
 *   the running thread and the number of calls of z_reschedule() of the model.
 *
 * @ingroup kernel_unit_sem_k_sem_reset
 */
ZTEST(sem_unit, test_gen_reset_wakes_two)
{
	unsigned int n0 = n_woken;

	ARG_UNUSED(n0);

	sem_prepare(&gen_sem, 0U, 2U);
	ref_install(1);
	ref_thread(&ref_a, 1);
	ref_wait(&ref_a, &gen_sem, K_FOREVER);
	ref_thread(&ref_b, 1);
	ref_wait(&ref_b, &gen_sem, K_FOREVER);
	env_sem = &gen_sem;

	/* step 4: t3 calls k_sem_reset() and wakes t1, t2 */
	n0 = n_woken;
	z_impl_k_sem_reset(&gen_sem);
	struct k_thread *expect4[] = {&ref_a, &ref_b};
	gen_assert_woken(n0, expect4, ARRAY_SIZE(expect4));
	zassert_equal(ref_ret(&ref_a), -EAGAIN);
	zassert_equal(ref_ret(&ref_b), -EAGAIN);
	zassert_equal(gen_sem.count, 0U);
	zassert_equal(gen_sem.limit, 2U);
	zassert_true(ref_is_ready(&ref_a));
	zassert_true(ref_is_ready(&ref_b));
	zassert_true(ref_is_ready(&ref_main));
	zassert_equal_ptr(_current, &ref_main);
	zassert_equal(ref_reschedules(), 1U);

	ref_assert_ok();
}

/**
 * @brief Generated from the probe Reach_TimeoutReturns of the model: a take returns -EAGAIN at its timeout.
 *
 * @details
 * The behavior of the model has 4 steps. ref_main is the model thread t3.
 * - 1. t3 calls k_sem_init(0, 2) returns 0
 * - 2. t3 calls k_sem_take(TICKS)
 * - 3. the environment
 * - 4. t3 returns from k_sem_take() with -11
 * - Expected: in each step, the return value, the woken threads, the count, the thread states,
 *   the running thread and the number of calls of z_reschedule() of the model.
 *
 * @ingroup kernel_unit_sem_k_sem_take
 */
ZTEST(sem_unit, test_gen_timeout_returns)
{
	unsigned int n0 = n_woken;

	ARG_UNUSED(n0);

	sem_prepare(&gen_sem, 0U, 0U);
	ref_install(0);
	ref_thread(&ref_a, 1);
	ref_thread(&ref_b, 1);
	env_sem = &gen_sem;

	/* step 1: t3 calls k_sem_init(0, 2) returns 0 */
	n0 = n_woken;
	zassert_equal(z_impl_k_sem_init(&gen_sem, 0U, 2U), 0);
	zassert_equal(gen_sem.count, 0U);
	zassert_equal(gen_sem.limit, 2U);
	zassert_true(ref_is_ready(&ref_a));
	zassert_true(ref_is_ready(&ref_b));
	zassert_true(ref_is_ready(&ref_main));
	zassert_equal_ptr(_current, &ref_main);
	zassert_equal(ref_reschedules(), 0U);

	/* step 2: t3 calls k_sem_take(TICKS) */
	gen_env_timeout();
	zassert_equal(z_impl_k_sem_take(&gen_sem, TEST_TIMEOUT), -EAGAIN);
	zassert_equal(gen_sem.count, 0U);
	zassert_equal(gen_sem.limit, 2U);
	zassert_true(ref_is_ready(&ref_a));
	zassert_true(ref_is_ready(&ref_b));
	zassert_true(ref_is_ready(&ref_main));
	zassert_equal_ptr(_current, &ref_main);
	zassert_equal(ref_reschedules(), 0U);

	ref_assert_ok();
}

static void gen_return_eagain_s3(void)
{
	unsigned int n0 = n_woken;

	/* step 3: t1 calls k_sem_reset() and wakes t3 */
	/* The state before the step (the state after step 2). */
	zassert_equal(gen_sem.count, 0U);
	zassert_equal(gen_sem.limit, 2U);
	zassert_true(ref_is_ready(&ref_a));
	zassert_true(ref_is_ready(&ref_b));
	zassert_true(ref_is_pending(&ref_main));
	zassert_equal_ptr(_current, &ref_a);
	zassert_equal(ref_reschedules(), 0U);

	z_impl_k_sem_reset(&gen_sem);
	struct k_thread *expect3[] = {&ref_main};
	gen_assert_woken(n0, expect3, ARRAY_SIZE(expect3));
	zassert_equal(ref_ret(&ref_main), -EAGAIN);
	zassert_equal(gen_sem.count, 0U);
	zassert_equal(gen_sem.limit, 2U);
	zassert_true(ref_is_ready(&ref_a));
	zassert_true(ref_is_ready(&ref_b));
	zassert_true(ref_is_ready(&ref_main));
	zassert_equal_ptr(_current, &ref_main);
	zassert_equal(ref_reschedules(), 1U);
}

/**
 * @brief Generated from the probe Reach_ReturnEagain of the model: a take returns -EAGAIN.
 *
 * @details
 * The behavior of the model has 4 steps. ref_main is the model thread t3.
 * - 1. t3 calls k_sem_init(0, 2) returns 0
 * - 2. t3 calls k_sem_take(FOREVER)
 * - 3. t1 calls k_sem_reset() and wakes t3
 * - 4. t3 returns from k_sem_take() with -11
 * - Expected: in each step, the return value, the woken threads, the count, the thread states,
 *   the running thread and the number of calls of z_reschedule() of the model.
 *
 * @ingroup kernel_unit_sem_k_sem_take
 */
ZTEST(sem_unit, test_gen_return_eagain)
{
	unsigned int n0 = n_woken;

	ARG_UNUSED(n0);

	sem_prepare(&gen_sem, 0U, 0U);
	ref_install(0);
	ref_thread(&ref_a, 1);
	ref_thread(&ref_b, 1);
	env_sem = &gen_sem;

	/* step 1: t3 calls k_sem_init(0, 2) returns 0 */
	n0 = n_woken;
	zassert_equal(z_impl_k_sem_init(&gen_sem, 0U, 2U), 0);
	zassert_equal(gen_sem.count, 0U);
	zassert_equal(gen_sem.limit, 2U);
	zassert_true(ref_is_ready(&ref_a));
	zassert_true(ref_is_ready(&ref_b));
	zassert_true(ref_is_ready(&ref_main));
	zassert_equal_ptr(_current, &ref_main);
	zassert_equal(ref_reschedules(), 0U);

	/* step 2: t3 calls k_sem_take(FOREVER) */
	ref_env_thread(&ref_a, gen_return_eagain_s3);
	zassert_equal(z_impl_k_sem_take(&gen_sem, K_FOREVER), -EAGAIN);
	zassert_equal(gen_sem.count, 0U);
	zassert_equal(gen_sem.limit, 2U);
	zassert_true(ref_is_ready(&ref_a));
	zassert_true(ref_is_ready(&ref_b));
	zassert_true(ref_is_ready(&ref_main));
	zassert_equal_ptr(_current, &ref_main);
	zassert_equal(ref_reschedules(), 1U);

	ref_assert_ok();
}

static void gen_return_ok_s3(void)
{
	unsigned int n0 = n_woken;

	/* step 3: t1 calls k_sem_give() and wakes t3 */
	/* The state before the step (the state after step 2). */
	zassert_equal(gen_sem.count, 0U);
	zassert_equal(gen_sem.limit, 2U);
	zassert_true(ref_is_ready(&ref_a));
	zassert_true(ref_is_ready(&ref_b));
	zassert_true(ref_is_pending(&ref_main));
	zassert_equal_ptr(_current, &ref_a);
	zassert_equal(ref_reschedules(), 0U);

	z_impl_k_sem_give(&gen_sem);
	struct k_thread *expect3[] = {&ref_main};
	gen_assert_woken(n0, expect3, ARRAY_SIZE(expect3));
	zassert_equal(ref_ret(&ref_main), 0);
	zassert_equal(gen_sem.count, 0U);
	zassert_equal(gen_sem.limit, 2U);
	zassert_true(ref_is_ready(&ref_a));
	zassert_true(ref_is_ready(&ref_b));
	zassert_true(ref_is_ready(&ref_main));
	zassert_equal_ptr(_current, &ref_main);
	zassert_equal(ref_reschedules(), 1U);
}

/**
 * @brief Generated from the probe Reach_ReturnOk of the model: a take returns 0 after a wait.
 *
 * @details
 * The behavior of the model has 4 steps. ref_main is the model thread t3.
 * - 1. t3 calls k_sem_init(0, 2) returns 0
 * - 2. t3 calls k_sem_take(FOREVER)
 * - 3. t1 calls k_sem_give() and wakes t3
 * - 4. t3 returns from k_sem_take() with 0
 * - Expected: in each step, the return value, the woken threads, the count, the thread states,
 *   the running thread and the number of calls of z_reschedule() of the model.
 *
 * @ingroup kernel_unit_sem_k_sem_take
 */
ZTEST(sem_unit, test_gen_return_ok)
{
	unsigned int n0 = n_woken;

	ARG_UNUSED(n0);

	sem_prepare(&gen_sem, 0U, 0U);
	ref_install(0);
	ref_thread(&ref_a, 1);
	ref_thread(&ref_b, 1);
	env_sem = &gen_sem;

	/* step 1: t3 calls k_sem_init(0, 2) returns 0 */
	n0 = n_woken;
	zassert_equal(z_impl_k_sem_init(&gen_sem, 0U, 2U), 0);
	zassert_equal(gen_sem.count, 0U);
	zassert_equal(gen_sem.limit, 2U);
	zassert_true(ref_is_ready(&ref_a));
	zassert_true(ref_is_ready(&ref_b));
	zassert_true(ref_is_ready(&ref_main));
	zassert_equal_ptr(_current, &ref_main);
	zassert_equal(ref_reschedules(), 0U);

	/* step 2: t3 calls k_sem_take(FOREVER) */
	ref_env_thread(&ref_a, gen_return_ok_s3);
	zassert_equal(z_impl_k_sem_take(&gen_sem, K_FOREVER), 0);
	zassert_equal(gen_sem.count, 0U);
	zassert_equal(gen_sem.limit, 2U);
	zassert_true(ref_is_ready(&ref_a));
	zassert_true(ref_is_ready(&ref_b));
	zassert_true(ref_is_ready(&ref_main));
	zassert_equal_ptr(_current, &ref_main);
	zassert_equal(ref_reschedules(), 1U);

	ref_assert_ok();
}

/**
 * @brief Generated from the probe Reach_GiveAtLimit of the model: a give at the limit does not change the count.
 *
 * @details
 * The behavior of the model has 2 steps. ref_main is the model thread t1.
 * - 1. t1 calls k_sem_init(2, 2) returns 0
 * - 2. t1 calls k_sem_give()
 * - Expected: in each step, the return value, the woken threads, the count, the thread states,
 *   the running thread and the number of calls of z_reschedule() of the model.
 *
 * @ingroup kernel_unit_sem_k_sem_give
 */
ZTEST(sem_unit, test_gen_give_at_limit)
{
	unsigned int n0 = n_woken;

	ARG_UNUSED(n0);

	sem_prepare(&gen_sem, 0U, 0U);
	ref_install(1);
	ref_thread(&ref_a, 1);
	ref_thread(&ref_b, 1);
	env_sem = &gen_sem;

	/* step 1: t1 calls k_sem_init(2, 2) returns 0 */
	n0 = n_woken;
	zassert_equal(z_impl_k_sem_init(&gen_sem, 2U, 2U), 0);
	zassert_equal(gen_sem.count, 2U);
	zassert_equal(gen_sem.limit, 2U);
	zassert_true(ref_is_ready(&ref_main));
	zassert_true(ref_is_ready(&ref_a));
	zassert_true(ref_is_ready(&ref_b));
	zassert_equal_ptr(_current, &ref_main);
	zassert_equal(ref_reschedules(), 0U);

	/* step 2: t1 calls k_sem_give() */
	n0 = n_woken;
	z_impl_k_sem_give(&gen_sem);
	gen_assert_woken(n0, NULL, 0);
	zassert_equal(gen_sem.count, 2U);
	zassert_equal(gen_sem.limit, 2U);
	zassert_true(ref_is_ready(&ref_main));
	zassert_true(ref_is_ready(&ref_a));
	zassert_true(ref_is_ready(&ref_b));
	zassert_equal_ptr(_current, &ref_main);
	zassert_equal(ref_reschedules(), 0U);

	ref_assert_ok();
}

#if !defined(CONFIG_NO_RUNTIME_CHECKS)
/**
 * @brief Generated from the probe Reach_InitRejected of the model: k_sem_init() rejects its arguments.
 *
 * @details
 * The behavior of the model has 1 steps. ref_main is the model thread t1.
 * - 1. t1 calls k_sem_init(0, 0) returns -22
 * - Expected: in each step, the return value, the woken threads, the count, the thread states,
 *   the running thread and the number of calls of z_reschedule() of the model.
 *
 * @ingroup kernel_unit_sem_k_sem_init
 */
ZTEST(sem_unit, test_gen_init_rejected)
{
	unsigned int n0 = n_woken;

	ARG_UNUSED(n0);

	sem_prepare(&gen_sem, 0U, 0U);
	ref_install(1);
	ref_thread(&ref_a, 1);
	ref_thread(&ref_b, 1);
	env_sem = &gen_sem;

	/* step 1: t1 calls k_sem_init(0, 0) returns -22 */
	n0 = n_woken;
	zassert_equal(z_impl_k_sem_init(&gen_sem, 0U, 0U), -EINVAL);
	zassert_equal(gen_sem.count, 0U);
	zassert_equal(gen_sem.limit, 0U);
	zassert_true(ref_is_ready(&ref_main));
	zassert_true(ref_is_ready(&ref_a));
	zassert_true(ref_is_ready(&ref_b));
	zassert_equal_ptr(_current, &ref_main);
	zassert_equal(ref_reschedules(), 0U);

	ref_assert_ok();
}
#endif

static void gen_woken_preempts_s3(void)
{
	unsigned int n0 = n_woken;

	/* step 3: t1 calls k_sem_give() and wakes t3 */
	/* The state before the step (the state after step 2). */
	zassert_equal(gen_sem.count, 0U);
	zassert_equal(gen_sem.limit, 2U);
	zassert_true(ref_is_ready(&ref_a));
	zassert_true(ref_is_ready(&ref_b));
	zassert_true(ref_is_pending(&ref_main));
	zassert_equal_ptr(_current, &ref_a);
	zassert_equal(ref_reschedules(), 0U);

	z_impl_k_sem_give(&gen_sem);
	struct k_thread *expect3[] = {&ref_main};
	gen_assert_woken(n0, expect3, ARRAY_SIZE(expect3));
	zassert_equal(ref_ret(&ref_main), 0);
	zassert_equal(gen_sem.count, 0U);
	zassert_equal(gen_sem.limit, 2U);
	zassert_true(ref_is_ready(&ref_a));
	zassert_true(ref_is_ready(&ref_b));
	zassert_true(ref_is_ready(&ref_main));
	zassert_equal_ptr(_current, &ref_main);
	zassert_equal(ref_reschedules(), 1U);
}

/**
 * @brief Generated from the probe Reach_WokenPreempts of the model: the thread that a give wakes preempts the giver.
 *
 * @details
 * The behavior of the model has 3 steps. ref_main is the model thread t3.
 * - 1. t3 calls k_sem_init(0, 2) returns 0
 * - 2. t3 calls k_sem_take(FOREVER)
 * - 3. t1 calls k_sem_give() and wakes t3
 * - Expected: in each step, the return value, the woken threads, the count, the thread states,
 *   the running thread and the number of calls of z_reschedule() of the model.
 *
 * @ingroup kernel_unit_sem_k_sem_give
 */
ZTEST(sem_unit, test_gen_woken_preempts)
{
	unsigned int n0 = n_woken;

	ARG_UNUSED(n0);

	sem_prepare(&gen_sem, 0U, 0U);
	ref_install(0);
	ref_thread(&ref_a, 1);
	ref_thread(&ref_b, 1);
	env_sem = &gen_sem;

	/* step 1: t3 calls k_sem_init(0, 2) returns 0 */
	n0 = n_woken;
	zassert_equal(z_impl_k_sem_init(&gen_sem, 0U, 2U), 0);
	zassert_equal(gen_sem.count, 0U);
	zassert_equal(gen_sem.limit, 2U);
	zassert_true(ref_is_ready(&ref_a));
	zassert_true(ref_is_ready(&ref_b));
	zassert_true(ref_is_ready(&ref_main));
	zassert_equal_ptr(_current, &ref_main);
	zassert_equal(ref_reschedules(), 0U);

	/* step 2: t3 calls k_sem_take(FOREVER) */
	ref_env_thread(&ref_a, gen_woken_preempts_s3);
	zassert_equal(z_impl_k_sem_take(&gen_sem, K_FOREVER), 0);
	zassert_equal_ptr(_current, &ref_main);
	zassert_equal(gen_sem.count, 0U);

	ref_assert_ok();
}

#if defined(CONFIG_POLL) && !defined(CONFIG_KERNEL_UNIT_SEM_REAL_SCHED)
/**
 * @brief Generated from the probe Reach_PollResched of the model: with CONFIG_POLL, a give ends in z_reschedule().
 *
 * @details
 * The behavior of the model has 2 steps. ref_main is the model thread t1.
 * - 1. t1 calls k_sem_init(0, 2) returns 0
 * - 2. t1 calls k_sem_give()
 * - Expected: in each step, the return value, the woken threads, the count, the thread states,
 *   the running thread and the number of calls of z_reschedule() of the model.
 *
 * @ingroup kernel_unit_sem_k_sem_give
 */
ZTEST(sem_unit, test_gen_poll_resched)
{
	unsigned int n0 = n_woken;

	ARG_UNUSED(n0);

	sem_prepare(&gen_sem, 0U, 0U);
	ref_install(1);
	ref_thread(&ref_a, 1);
	env_sem = &gen_sem;

	/* step 1: t1 calls k_sem_init(0, 2) returns 0 */
	n0 = n_woken;
	zassert_equal(z_impl_k_sem_init(&gen_sem, 0U, 2U), 0);
	zassert_equal(gen_sem.count, 0U);
	zassert_equal(gen_sem.limit, 2U);
	zassert_true(ref_is_ready(&ref_main));
	zassert_true(ref_is_ready(&ref_a));
	zassert_equal_ptr(_current, &ref_main);
	zassert_equal(ref_reschedules(), 0U);
	zassert_equal(z_handle_obj_poll_events_fake.call_count, 0);

	/* step 2: t1 calls k_sem_give() */
	n0 = n_woken;
	z_handle_obj_poll_events_fake.return_val = true;
	z_impl_k_sem_give(&gen_sem);
	zassert_equal(z_handle_obj_poll_events_fake.arg1_val, 2);
	gen_assert_woken(n0, NULL, 0);
	zassert_equal(gen_sem.count, 1U);
	zassert_equal(gen_sem.limit, 2U);
	zassert_true(ref_is_ready(&ref_main));
	zassert_true(ref_is_ready(&ref_a));
	zassert_equal_ptr(_current, &ref_main);
	zassert_equal(ref_reschedules(), 1U);
	zassert_equal(z_handle_obj_poll_events_fake.call_count, 1);

	ref_assert_ok();
}
#endif
