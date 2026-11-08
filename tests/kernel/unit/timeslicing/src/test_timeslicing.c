/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/**
 * @defgroup kernel_unit_timeslicing kernel/timeslicing.c
 * @ingroup kernel_unit_tests
 * @brief Design specification of kernel/timeslicing.c, written as unit tests on the fakes of
 * kernel/sched.c.
 *
 * @par The unit
 * kernel/timeslicing.c keeps one slice timer for each CPU. With
 * @kconfig{CONFIG_TIMESLICE_PER_THREAD}, each thread can also have its own
 * slice (k_thread_time_slice_set()). The tick calls z_time_slice(). When the
 * slice of the current thread has expired, z_time_slice() calls the callback
 * of the thread, and then moves the current thread behind its peers of the
 * same priority with move_current_to_end_of_prio_q().
 *
 * @par The rule under test
 * The docs say that a cooperative thread keeps the CPU until it makes itself
 * unready. A thread that holds the scheduler lock (k_sched_lock()) keeps the
 * CPU as well. The global slice keeps both rules: z_time_slice_size() gives no
 * slice to a thread that is not preemptible. The per-thread slice does not
 * check this (finding TS-1, claude/kernel-unit/tla/findings.md). The tests that
 * state the rule for the per-thread slice are marked ZTEST_EXPECT_FAIL(), and
 * the tests of the global slice and of the preemptible threads pass.
 *
 * @par Interfaces below timeslicing.c
 * - Scheduler (kernel/sched.c, fake group sched_queue): move_current_to_end_of_prio_q().
 * - Timeouts (fake group timeout): z_add_timeout(), z_try_abort_timeout().
 * - Data of init.c (fake group init): _kernel, z_idle_threads.
 * - Architecture (fake group arch) and fatal errors (fake group fatal).
 *
 * @par Kconfig options that change timeslicing.c
 * - @kconfig{CONFIG_TIMESLICE_PER_THREAD}: slice_time(), z_time_slice_size()
 *   and k_thread_time_slice_set(). The per-thread tests compile only with it.
 * - @kconfig{CONFIG_SWAP_NONATOMIC}: the variable pending_current in
 *   z_time_slice().
 */

#include <string.h>
#include <zephyr/ztest.h>
#include <kernel_unit.h>
#include <fakes/sched_queue.h>
#include <fakes/timeout.h>
#include <fakes/assert.h>
#include <kernel/timeslicing.c>

/** The current thread of the test. It is cooperative or preemptible, by the test. */
static struct k_thread t1;

/** Number of calls of the callback of the thread slice. */
static unsigned int handler_calls;

/** Thread that the callback received. */
static struct k_thread *handler_thread;

#ifdef CONFIG_TIMESLICE_PER_THREAD
/* The callback of a thread slice. It only records the call. */
static void slice_handler(struct k_thread *thread, void *data)
{
	ARG_UNUSED(data);

	handler_calls++;
	handler_thread = thread;
}
#endif /* CONFIG_TIMESLICE_PER_THREAD */

/* A new thread with a priority. Its state is "ready", so it is not prevented from running. */
static void thread_setup(struct k_thread *thread, int prio)
{
	memset(thread, 0, sizeof(*thread));
	thread->base.prio = (int8_t)prio;
}

/*
 * The scheduler lock of k_sched_lock() (kernel/scheduler.c): the count
 * sched_locked goes down by one. The unit reads it in thread_is_preemptible().
 */
static void sched_lock_of(struct k_thread *thread)
{
	--thread->base.sched_locked;
}

/*
 * The end of a time slice: the timer interrupt of the slice (slice_timeout(),
 * the real handler), then the tick calls z_time_slice().
 */
static void slice_end(void)
{
	slice_timeout(&slice_timeouts[0]);
	z_time_slice();
}

static void timeslicing_unit_before(void *fixture)
{
	ARG_UNUSED(fixture);

	thread_setup(&t1, K_PRIO_COOP(0));
	_kernel.cpus[0].idle_thread = &z_idle_threads[0];
	_kernel.cpus[0].current = &t1;
	_kernel.ready_q.cache = &t1;
	slice_expired[0] = false;
#ifdef CONFIG_SWAP_NONATOMIC
	pending_current = NULL;
#endif
	handler_calls = 0U;
	handler_thread = NULL;
}

static void timeslicing_unit_after(void *fixture)
{
	ARG_UNUSED(fixture);

#ifdef CONFIG_ASSERT
	if (assert_post_action_fake.call_count != 0U) {
		TC_PRINT("%u failed __ASSERT() in the test\n", assert_post_action_fake.call_count);
		ztest_test_fail();
	}
#endif
}

ZTEST_SUITE(timeslicing_unit, NULL, NULL, timeslicing_unit_before, timeslicing_unit_after, NULL);

/**
 * @brief A global slice does not give the CPU of a cooperative thread away.
 *
 * @details
 * - Setup: t1 is cooperative and current. The global slice is 10 ms, and the
 *   thread has no slice of its own.
 * - Action: the slice of t1 ends (slice_end()).
 * - Expected: no callback, and no call of move_current_to_end_of_prio_q().
 *   z_time_slice_size() gives no slice to a thread that is not preemptible.
 *
 * @ingroup kernel_unit_timeslicing
 * @see z_time_slice_size(), z_time_slice()
 */
ZTEST(timeslicing_unit, test_global_slice_does_not_yield_cooperative_thread)
{
	k_sched_time_slice_set(10, 0);

	slice_end();

	zassert_equal(handler_calls, 0U);
	zassert_equal(move_current_to_end_of_prio_q_fake.call_count, 0U,
		      "the global slice gave the CPU of a cooperative thread");
}

/**
 * @brief A global slice rotates a preemptible thread at its end.
 *
 * @details
 * - Setup: t1 is preemptible (priority 1) and current. The global slice is 10 ms.
 * - Action: the slice of t1 ends.
 * - Expected: move_current_to_end_of_prio_q() is called once. This is the
 *   round robin of the global slice. The test shows that the fake works.
 *
 * @ingroup kernel_unit_timeslicing
 * @see z_time_slice()
 */
ZTEST(timeslicing_unit, test_global_slice_yields_preemptible_thread)
{
	thread_setup(&t1, K_PRIO_PREEMPT(1));
	_kernel.cpus[0].current = &t1;
	_kernel.ready_q.cache = &t1;
	k_sched_time_slice_set(10, 0);

	slice_end();

	zassert_equal(move_current_to_end_of_prio_q_fake.call_count, 1U);
	zassert_equal(handler_calls, 0U);
}

/**
 * @brief A global slice does not give the CPU of a thread that holds the scheduler lock.
 *
 * @details
 * - Setup: t1 is preemptible (priority 1), current, and holds the scheduler
 *   lock (sched_locked is decremented, as k_sched_lock() does). The global
 *   slice is 10 ms.
 * - Action: the slice of t1 ends.
 * - Expected: no call of move_current_to_end_of_prio_q(). thread_is_preemptible()
 *   is false, so z_time_slice_size() gives no slice. The global slice honours
 *   the lock.
 *
 * @ingroup kernel_unit_timeslicing
 * @see z_time_slice_size(), thread_is_preemptible()
 */
ZTEST(timeslicing_unit, test_global_slice_honours_sched_lock)
{
	thread_setup(&t1, K_PRIO_PREEMPT(1));
	_kernel.cpus[0].current = &t1;
	_kernel.ready_q.cache = &t1;
	sched_lock_of(&t1);
	k_sched_time_slice_set(10, 0);

	slice_end();

	zassert_equal(handler_calls, 0U);
	zassert_equal(move_current_to_end_of_prio_q_fake.call_count, 0U,
		      "the global slice gave the CPU of a thread with the scheduler lock");
}

#ifdef CONFIG_TIMESLICE_PER_THREAD
/*
 * Finding TS-1, part 1 (claude/kernel-unit/tla/findings.md). A per-thread
 * slice does not check that the thread is preemptible. Expected failure: the
 * test asserts the rule of the cooperative class.
 */
ZTEST_EXPECT_FAIL(timeslicing_unit, test_per_thread_slice_does_not_yield_cooperative_thread);

/**
 * @brief The end of its own slice does not give the CPU of a cooperative thread away.
 *
 * @details
 * Finding TS-1, part 1 (property: cooperative threads keep the CPU until they
 * make themselves unready, claude/kernel-unit/tla/findings.md).
 * - Setup: t1 is cooperative and current. It has a per-thread slice of 5 ticks
 *   and a callback.
 * - Action: the slice of t1 ends (slice_end()).
 * - Expected by the rule (asserted last, fails now): the callback runs once,
 *   and move_current_to_end_of_prio_q() is not called. The code calls it, so a
 *   ready thread of the same priority gets the CPU at the slice end.
 *
 * @ingroup kernel_unit_timeslicing
 * @see z_time_slice_size(), z_time_slice()
 */
ZTEST(timeslicing_unit, test_per_thread_slice_does_not_yield_cooperative_thread)
{
	k_thread_time_slice_set(&t1, 5, slice_handler, NULL);

	slice_end();

	zassert_equal(handler_calls, 1U);
	zassert_equal_ptr(handler_thread, &t1);
	/* TS-1, part 1: the cooperative thread keeps the CPU at its slice end. */
	zassert_equal(move_current_to_end_of_prio_q_fake.call_count, 0U,
		      "TS-1: the slice end gave the CPU of a cooperative thread");
}

/**
 * @brief The end of its own slice rotates a preemptible thread.
 *
 * @details
 * - Setup: t1 is preemptible (priority 1), current, with a per-thread slice of 5
 *   ticks and a callback.
 * - Action: the slice of t1 ends.
 * - Expected: the callback runs once, and move_current_to_end_of_prio_q() is
 *   called once. This is the normal rotation of a preemptible thread.
 *
 * @ingroup kernel_unit_timeslicing
 * @see z_time_slice()
 */
ZTEST(timeslicing_unit, test_per_thread_slice_yields_preemptible_thread)
{
	thread_setup(&t1, K_PRIO_PREEMPT(1));
	_kernel.cpus[0].current = &t1;
	_kernel.ready_q.cache = &t1;
	k_thread_time_slice_set(&t1, 5, slice_handler, NULL);

	slice_end();

	zassert_equal(handler_calls, 1U);
	zassert_equal(move_current_to_end_of_prio_q_fake.call_count, 1U);
}

/*
 * Finding TS-1, part 2 (claude/kernel-unit/tla/findings.md). The per-thread
 * path of z_time_slice_size() does not read the scheduler lock. Expected
 * failure: the test asserts that the lock keeps the CPU.
 */
ZTEST_EXPECT_FAIL(timeslicing_unit, test_per_thread_slice_does_not_break_sched_lock);

/**
 * @brief The end of its own slice does not give the CPU of a thread that holds the scheduler lock.
 *
 * @details
 * Finding TS-1, part 2 (claude/kernel-unit/tla/findings.md).
 * - Setup: t1 is preemptible (priority 1), current, holds the scheduler lock,
 *   and has a per-thread slice of 5 ticks and a callback.
 * - Action: the slice of t1 ends.
 * - Expected by the rule (asserted last, fails now): the callback runs once,
 *   and move_current_to_end_of_prio_q() is not called. A locked thread keeps
 *   the CPU until it unlocks. The code calls the move, so a ready thread of the
 *   same priority gets the CPU inside k_sched_lock().
 *
 * @ingroup kernel_unit_timeslicing
 * @see z_time_slice_size(), thread_is_preemptible()
 */
ZTEST(timeslicing_unit, test_per_thread_slice_does_not_break_sched_lock)
{
	thread_setup(&t1, K_PRIO_PREEMPT(1));
	_kernel.cpus[0].current = &t1;
	_kernel.ready_q.cache = &t1;
	sched_lock_of(&t1);
	k_thread_time_slice_set(&t1, 5, slice_handler, NULL);

	slice_end();

	zassert_equal(handler_calls, 1U);
	/* TS-1, part 2: the locked thread keeps the CPU at its slice end. */
	zassert_equal(move_current_to_end_of_prio_q_fake.call_count, 0U,
		      "TS-1: the slice end gave the CPU of a thread with the scheduler lock");
}
#endif /* CONFIG_TIMESLICE_PER_THREAD */
