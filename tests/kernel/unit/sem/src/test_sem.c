/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/**
 * @defgroup kernel_unit_sem kernel/sem.c
 * @ingroup kernel_unit_tests
 * @brief Design specification of kernel/sem.c, written as unit tests.
 *
 * @par The semaphore object
 * A semaphore (@c struct @c k_sem) is a counting semaphore with these parts:
 * - @c count: the number of times that threads can take the semaphore
 *   without a wait.
 * - @c limit: the maximum count. k_sem_give() does not increment the count
 *   above the limit. The limit is not 0.
 * - @c wait_q: the wait queue of the threads that wait in k_sem_take().
 * - @c poll_events: with @kconfig{CONFIG_POLL}, the k_poll() events on the
 *   semaphore.
 * - @c obj_core: with @kconfig{CONFIG_OBJ_CORE_SEM}, the link of the
 *   semaphore into the object core list of its type.
 *
 * @par Operations
 * - k_sem_init() sets the count and the limit and initializes the other
 *   parts. It rejects a limit of 0 and a count above the limit.
 * - k_sem_give() hands the semaphore to one waiting thread. If no thread
 *   waits, it increments the count (up to the limit) and signals the poll
 *   events.
 * - k_sem_take() decrements the count if the count is not 0. Otherwise it
 *   returns -EBUSY (timeout K_NO_WAIT) or waits on the wait queue.
 * - k_sem_reset() sets the count to 0 and wakes all waiting threads with
 *   -EAGAIN. It does not signal the poll events (since Zephyr v4.5.0).
 * - k_sem_count_get() returns the count. It is static inline in
 *   @c zephyr/kernel.h. sem.c has only its verification function.
 *
 * A thread waits only if the count is 0, and k_sem_give() does not increment
 * the count if it wakes a thread. Thus, while a thread waits, the count stays
 * 0.
 *
 * @par One lock for all semaphores
 * sem.c has one spinlock for all semaphores, the static @c sem_lock. A lock
 * in each semaphore needs more RAM, and applications use many semaphores.
 * The cost is contention: two CPUs that use different semaphores also wait
 * for each other.
 *
 * k_sem_give(), k_sem_take() and k_sem_reset() lock @c sem_lock before they
 * read the count or use the wait queue. k_spin_lock() locks the interrupts
 * with arch_irq_lock() and returns a key. Each path releases the lock
 * exactly once, with the same key, as its last call to the layers below:
 * - k_spin_unlock(), if no thread became ready.
 * - z_reschedule(), if the operation made a thread ready. z_reschedule()
 *   releases the lock and can switch to the ready thread.
 * - z_pend_curr(), if k_sem_take() must wait. z_pend_curr() adds the current
 *   thread to the wait queue, releases the lock and switches threads in one
 *   step. Thus no k_sem_give() can occur between the decision to wait and
 *   the wait.
 *
 * k_sem_init() and k_sem_count_get() do not lock @c sem_lock.
 *
 * @par Interfaces below sem.c
 * - Scheduler (@c ksched.h): z_sched_wake(), z_reschedule(), z_pend_curr().
 * - Wait queue (@c wait_q.h): z_waitq_init().
 * - Poll (@c kernel_internal.h): z_handle_obj_poll_events().
 * - Object core: k_obj_core_init_and_link(), K_OBJ_TYPE_DEFINE().
 * - Kernel objects: k_object_init().
 * - System call checks: K_SYSCALL_OBJ(), K_SYSCALL_OBJ_INIT(), K_OOPS().
 * - Architecture: arch_irq_lock() and arch_irq_unlock() through
 *   k_spin_lock() and k_spin_unlock(), and arch_is_in_isr() in an
 *   assertion.
 *
 * @kunit_interfaces
 *
 * @par Kconfig options that change sem.c
 * - @kconfig{CONFIG_POLL}: the poll events of the semaphore.
 * - @kconfig{CONFIG_OBJ_CORE_SEM}: the object core link and the object type.
 * - @kconfig{CONFIG_USERSPACE}: the verification functions z_vrfy_k_sem_*()
 *   and the kernel object of the semaphore.
 * - The CHECKIF() options for the argument check of k_sem_init():
 *   @kconfig{CONFIG_RUNTIME_ERROR_CHECKS} (default) returns -EINVAL,
 *   @kconfig{CONFIG_NO_RUNTIME_CHECKS} does no check,
 *   @kconfig{CONFIG_ASSERT_ON_ERRORS} asserts.
 * - @kconfig{CONFIG_ASSERT}: the assertion in k_sem_take() that an ISR does
 *   not wait.
 * - @kconfig{CONFIG_SPIN_VALIDATE}: the checks of the spinlock in
 *   @c zephyr/spinlock.h. The scenarios with CONFIG_ASSERT set it: since
 *   Zephyr v4.5.0, CONFIG_ASSERT does not enable it.
 *
 * @par Test method
 * The tests call z_impl_k_sem_*() and z_vrfy_k_sem_*() directly. All calls
 * below sem.c go to FFF fakes. The fake unit_arch_irq_lock() returns
 * KERNEL_UNIT_IRQ_KEY. Thus a test can follow the key to the call that
 * releases the lock. The FFF call history gives the order of the calls.
 * The tests with the prefix @c test_ref_ install the reference fake of the
 * scheduler contract in place of scripted return values (see "Tests on the
 * reference scheduler" below). Then the scheduler has threads with
 * priorities and wait queues.
 * The scenarios in @c testcase.yaml build the tests once for each Kconfig
 * option above. A test that applies only to some configurations is in an
 * @c \#ifdef block, or it calls ztest_test_skip().
 *
 * @par Structure of the tests
 * Each public function of sem.c has one group below this group. A system
 * call has one group for z_impl_k_sem_*() and z_vrfy_k_sem_*(). The static
 * functions and the data of sem.c have the last group. Each test is in the
 * group of the function under test. The rules below (locking, system call
 * verification, object core, reference scheduler) apply to more than one
 * function. Their tests are in the group of the function that they call.
 *
 * @par Locking
 * One spinlock, @c sem_lock, protects all semaphores. Each path releases it
 * exactly once.
 * Each path of k_sem_give(), k_sem_take() and k_sem_reset() locks
 * @c sem_lock once, as its first call to the layers below. The only call
 * before it is arch_is_in_isr() in the assertion of k_sem_take(). Each path
 * releases the lock once, as its last call, with the key of the lock. The
 * release is k_spin_unlock() (seen as arch_irq_unlock()), z_reschedule() or
 * z_pend_curr(). The count changes only while the lock is held.
 *
 * @par System call verification
 * With CONFIG_USERSPACE, each verification function checks the semaphore
 * object before it calls the implementation.
 * A system call from a user thread goes to z_vrfy_k_sem_*(). This function
 * checks with K_SYSCALL_OBJ() that the pointer is a semaphore object of the
 * kernel that the thread has access to. z_vrfy_k_sem_init() uses
 * K_SYSCALL_OBJ_INIT(): the object can be initialized or not. The other
 * functions use K_SYSCALL_OBJ(): the object must be initialized. If the
 * check fails, K_OOPS() stops the thread. Otherwise the function calls
 * z_impl_k_sem_*() with the same arguments and returns its result.
 *
 * In the test, K_OOPS() calls the fake unit_syscall_oops(), and this fake
 * returns. The real K_OOPS() does not return. Thus the tests check that the
 * oops occurs before the implementation changes the semaphore, not that
 * the implementation does not run.
 *
 * @par Object core
 * With CONFIG_OBJ_CORE_SEM, sem.c registers the semaphore object type and
 * links each semaphore to it.
 * K_OBJ_TYPE_DEFINE() defines the object type @c obj_type_sem, fully
 * initialized at build time, in the iterable section @c k_obj_type. The type
 * has the ID, the offset of the object core, and the range of the permanent
 * objects (the section @c k_sem). Thus the type is usable before any
 * initialization code runs. At boot, the object core code only adds the type
 * to the list of types and links the semaphores that K_SEM_DEFINE() defines.
 * k_sem_init() links each semaphore that it initializes.
 *
 * @par Tests on the reference scheduler
 * The tests with the prefix @c test_ref_ run k_sem_give(), k_sem_take() and
 * k_sem_reset() with the reference fake of the scheduler.
 * These tests install the reference fake of the scheduler contract (group
 * @c kernel_unit_sched_ref in @c kernel_unit_sched_ref.h) in place of
 * scripted return values. The threads
 * of a test have priorities, and the wait queue of the semaphore has the
 * order of the contract: a higher priority first, then the order of arrival.
 * A wait of k_sem_take() runs the environment of the test (another thread, an
 * ISR or a timeout) and returns the value that the waker gave. Thus a test
 * runs both halves of a hand-over, the give and the take, through the
 * scheduler. Each test ends with ref_assert_ok(): the invariants of the
 * contract hold, also the rule that the CPU runs a thread with the highest
 * priority.
 *
 * The scenario @c kernel.unit.sem.real_sched
 * (@kconfig{CONFIG_KERNEL_UNIT_SEM_REAL_SCHED}) runs the same tests on the
 * real @c kernel/sched.c. The scheduler is then the real code on the model of
 * the platform, as in the application sched (adapter
 * @c kernel_unit_sched_adapter.inc). The tests call the helpers ref_*(): each
 * helper has two implementations, one for the reference fake and one for the
 * real scheduler. The assertions are the same in both builds. The binary of
 * this scenario has only the tests test_ref_*: the other tests need the
 * scripted fakes of the scheduler.
 *
 * Priorities in these tests are Zephyr priorities: a lower number is a higher
 * priority.
 */

/**
 * @defgroup kernel_unit_sem_k_sem_init k_sem_init()
 * @ingroup kernel_unit_sem
 * @brief k_sem_init() sets the count and the limit and initializes the parts of the semaphore.
 *
 * k_sem_init() first checks its arguments with CHECKIF(). The Kconfig
 * options of CHECKIF() change what an invalid argument causes. Then
 * k_sem_init() writes the count and the limit. It initializes the wait
 * queue, the poll events and the kernel object. Its last step is the link of
 * the object core. It does not lock @c sem_lock: until k_sem_init()
 * returns, only the caller uses the semaphore.
 *
 * @par Functions in kernel/sem.c
 * - z_impl_k_sem_init()
 * - z_vrfy_k_sem_init(), with @kconfig{CONFIG_USERSPACE}
 */

/**
 * @defgroup kernel_unit_sem_k_sem_give k_sem_give()
 * @ingroup kernel_unit_sem
 * @brief k_sem_give() hands the semaphore to a waiting thread, or increments the count.
 *
 * k_sem_give() first tries to wake one thread from the wait queue with
 * z_sched_wake(). If a thread wakes, the semaphore goes to this thread: its
 * k_sem_take() returns 0, and the count does not change. If no thread
 * wakes, k_sem_give() increments the count, but not above the limit, and
 * signals the poll events (see @ref kernel_unit_sem_static).
 *
 * @par Functions in kernel/sem.c
 * - z_impl_k_sem_give()
 * - z_vrfy_k_sem_give(), static inline, with @kconfig{CONFIG_USERSPACE}
 */

/**
 * @defgroup kernel_unit_sem_k_sem_take k_sem_take()
 * @ingroup kernel_unit_sem
 * @brief k_sem_take() decrements the count, returns -EBUSY, or waits.
 *
 * If the count is not 0, k_sem_take() decrements it and returns 0 at once,
 * for each timeout. If the count is 0 and the timeout is K_NO_WAIT, it
 * returns -EBUSY. Otherwise it waits on the wait queue with z_pend_curr()
 * and returns the result of the wait: 0 if k_sem_give() woke the thread,
 * -EAGAIN at the timeout or after k_sem_reset(). An ISR must not wait, so
 * with CONFIG_ASSERT, k_sem_take() asserts that an ISR gives K_NO_WAIT. In an
 * ISR, a wait reaches z_pend_curr(), and the scheduler refuses it with a
 * panic in every build. Without CONFIG_ASSERT, k_sem_take() has no earlier
 * check of its own.
 *
 * @par Functions in kernel/sem.c
 * - z_impl_k_sem_take()
 * - z_vrfy_k_sem_take(), static inline, with @kconfig{CONFIG_USERSPACE}
 */

/**
 * @defgroup kernel_unit_sem_k_sem_reset k_sem_reset()
 * @ingroup kernel_unit_sem
 * @brief k_sem_reset() sets the count to 0 and makes all waiting threads stop their wait with
 * -EAGAIN.
 *
 * k_sem_reset() wakes the threads of the wait queue one by one with
 * z_sched_wake() until the queue is empty. Each woken thread gets the
 * return value -EAGAIN. Then k_sem_reset() sets the count to 0. It does not
 * signal the poll events (see @ref kernel_unit_sem_static): after a reset
 * no token is available, and a polling thread stays pending. It reschedules
 * once if it woke a thread.
 *
 * @par Functions in kernel/sem.c
 * - z_impl_k_sem_reset()
 * - z_vrfy_k_sem_reset(), static inline, with @kconfig{CONFIG_USERSPACE}
 */

/**
 * @defgroup kernel_unit_sem_k_sem_count_get k_sem_count_get()
 * @ingroup kernel_unit_sem
 * @brief k_sem_count_get() returns the count without a lock.
 *
 * z_impl_k_sem_count_get() is static inline in @c zephyr/kernel.h. It reads
 * one word, so it needs no lock. The value can be old when the caller uses
 * it.
 *
 * @par Functions in kernel/sem.c
 * - z_vrfy_k_sem_count_get(), static inline, with @kconfig{CONFIG_USERSPACE}.
 *   sem.c has no z_impl_k_sem_count_get().
 */

/**
 * @defgroup kernel_unit_sem_static Static functions and data
 * @ingroup kernel_unit_sem
 * @brief The static functions of sem.c, and the data that sem.c defines.
 *
 * @par Poll events
 * With CONFIG_POLL, k_sem_give() signals K_POLL_STATE_SEM_AVAILABLE to the
 * poll events. k_sem_reset() does not signal them (since Zephyr v4.5.0).
 * The static function sem_handle_poll_events() calls
 * z_handle_obj_poll_events() with the list @c poll_events and the state
 * K_POLL_STATE_SEM_AVAILABLE. It returns true if a polling thread became
 * ready. Then the caller reschedules. Without CONFIG_POLL, the function
 * returns false.
 *
 * k_sem_give() signals the poll events only if it did not wake a waiting
 * thread. k_sem_reset() never signals them: it sets the count to 0, so no
 * token is available. A polling thread stays pending until a k_sem_give() or
 * the timeout of the poll. The tests of these two rules are in the groups of
 * k_sem_give() and k_sem_reset().
 *
 * @par Functions in kernel/sem.c
 * - sem_handle_poll_events(), static inline. It has no test of its own.
 *   The tests of k_sem_give() and k_sem_reset() call it.
 *
 * @par Data in kernel/sem.c
 * - @c obj_type_sem (K_OBJ_TYPE_DEFINE(), an initialized @c struct
 *   @c k_obj_type), with @kconfig{CONFIG_OBJ_CORE_SEM}. The tests of the
 *   object type are in this group.
 */

#include <string.h>
#include <zephyr/ztest.h>
#include <kernel_unit.h>
#ifdef CONFIG_KERNEL_UNIT_SEM_REAL_SCHED
#include <kernel_unit_platform.h>
#include <kernel_unit_sched_contract.h>
#include <fakes/timeout.h>
#include <fakes/timeslicing.h>
#include <fakes/thread.h>
#include <fakes/fatal.h>
#else
#include <kernel_unit_models.h>
#include <kernel_unit_sched_ref.h>
#endif
#ifdef CONFIG_OBJ_CORE
#include <fakes/obj_core.h>
#endif
#ifdef CONFIG_USERSPACE
#include <fakes/kobject.h>
#endif
#ifdef CONFIG_ASSERT
#include <fakes/assert.h>
#endif

#ifdef CONFIG_KERNEL_UNIT_SEM_REAL_SCHED
/* The scheduler of the unit: the real sched.c, and the adapter of its contract tests. */
#include <kernel/sched.c>
#include <kernel_unit_sched_adapter.inc>

/*
 * Two spies on the calls of sem.c into the scheduler, in place of the trace
 * of the reference fake. They call the real function. The macros come after
 * the spies, so that only the calls in sem.c go through them.
 */
static unsigned int n_reschedules;
static struct k_thread *spied_woken[4];
static size_t n_spied_woken;

static void spy_z_reschedule(struct k_spinlock *lock, k_spinlock_key_t key)
{
	n_reschedules++;
	z_reschedule(lock, key);
}

static bool spy_z_sched_wake(_wait_q_t *wait_q, int swap_retval, void *swap_data)
{
	struct k_thread *first = _priq_wait_best(&wait_q->waitq);
	bool woke = z_sched_wake(wait_q, swap_retval, swap_data);

	if (woke && (n_spied_woken < ARRAY_SIZE(spied_woken))) {
		spied_woken[n_spied_woken++] = first;
	}

	return woke;
}

#define z_reschedule  spy_z_reschedule
#define z_sched_wake  spy_z_sched_wake
#endif /* CONFIG_KERNEL_UNIT_SEM_REAL_SCHED */

#include <kernel/sem.c>

#ifdef CONFIG_KERNEL_UNIT_TRACE
#include <kernel_unit_trace.h>

/*
 * The trace hook (kernel_unit_trace.h, scenarios kernel.unit.sem.trace*):
 * each call of z_impl_k_sem_init(), z_impl_k_sem_give(), z_impl_k_sem_take()
 * and z_impl_k_sem_reset() in this file goes through a wrapper that writes
 * the start and the end of the call. The calls of sem.c into the fakes
 * write their own lines. The trace module spec/tla/verification/trace/KSemTrace.tla
 * checks each trace against KSem.
 */
static struct kernel_unit_trace_obj trace_obj(struct k_sem *sem)
{
	return (struct kernel_unit_trace_obj){
		.obj = sem,
		.wait_q = &sem->wait_q,
#ifdef CONFIG_POLL
		.poll_events = &sem->poll_events,
#endif
		.count = &sem->count,
		.limit = &sem->limit,
	};
}

static const char *trace_timeout(k_timeout_t timeout)
{
	if (K_TIMEOUT_EQ(timeout, K_NO_WAIT)) {
		return "NO_WAIT";
	}
	return K_TIMEOUT_EQ(timeout, K_FOREVER) ? "FOREVER" : "TICKS";
}

static int traced_k_sem_init(struct k_sem *sem, unsigned int initial_count, unsigned int limit)
{
	struct kernel_unit_trace_obj o = trace_obj(sem);
	const unsigned int args[] = {initial_count, limit};
	int ret;

	kernel_unit_trace_api_enter("init", &o, &sem_lock, NULL, args, ARRAY_SIZE(args));
	ret = z_impl_k_sem_init(sem, initial_count, limit);
	kernel_unit_trace_api_exit("init", sem, true, ret);

	return ret;
}

static void traced_k_sem_give(struct k_sem *sem)
{
	struct kernel_unit_trace_obj o = trace_obj(sem);

	kernel_unit_trace_api_enter("give", &o, &sem_lock, NULL, NULL, 0);
	z_impl_k_sem_give(sem);
	kernel_unit_trace_api_exit("give", sem, false, 0);
}

static int traced_k_sem_take(struct k_sem *sem, k_timeout_t timeout)
{
	struct kernel_unit_trace_obj o = trace_obj(sem);
	int ret;

	kernel_unit_trace_api_enter("take", &o, &sem_lock, trace_timeout(timeout), NULL, 0);
	ret = z_impl_k_sem_take(sem, timeout);
	kernel_unit_trace_api_exit("take", sem, true, ret);

	return ret;
}

static void traced_k_sem_reset(struct k_sem *sem)
{
	struct kernel_unit_trace_obj o = trace_obj(sem);

	kernel_unit_trace_api_enter("reset", &o, &sem_lock, NULL, NULL, 0);
	z_impl_k_sem_reset(sem);
	kernel_unit_trace_api_exit("reset", sem, false, 0);
}

#define z_impl_k_sem_init  traced_k_sem_init
#define z_impl_k_sem_give  traced_k_sem_give
#define z_impl_k_sem_take  traced_k_sem_take
#define z_impl_k_sem_reset traced_k_sem_reset
#endif /* CONFIG_KERNEL_UNIT_TRACE */

/* Value that fills a semaphore before a test, to show the fields that the unit writes. */
#define SEM_FILL 0xA5

/* Value of a semaphore field that SEM_FILL gives */
#define SEM_FILL_UINT 0xA5A5A5A5U

/* Timeout that is not K_NO_WAIT and not K_FOREVER */
#define TEST_TIMEOUT K_TICKS(10)

#ifndef CONFIG_KERNEL_UNIT_SEM_REAL_SCHED
/* Value of a spy record before the spy fake runs */
#define COUNT_UNSET 0xDEADBEEFU

/*
 * The semaphore that the spy fakes read. A spy fake records the count at
 * the time of its call. Thus a test sees the order of the state changes
 * and the calls to the layers below.
 */
static struct k_sem *spied_sem;
static unsigned int count_at_lock;
static unsigned int count_at_release;
static unsigned int count_at_poll;

/* Observers of the lock spies (kernel_unit_spy_on_lock()). */
static void observe_lock(void)
{
	count_at_lock = spied_sem->count;
}

static void observe_release(void)
{
	count_at_release = spied_sem->count;
}

/* Spy z_pend_curr(): record the count at the release of the lock, and return 0 (a wake). */
static int pend_spy(struct k_spinlock *lock, k_spinlock_key_t key, _wait_q_t *wait_q,
		    k_timeout_t timeout)
{
	ARG_UNUSED(lock);
	ARG_UNUSED(key);
	ARG_UNUSED(wait_q);
	ARG_UNUSED(timeout);

	count_at_release = spied_sem->count;

	return 0;
}

/* Spy z_handle_obj_poll_events(): record the count at the call, and return false. */
static __maybe_unused bool poll_spy(sys_dlist_t *events, uint32_t state)
{
	ARG_UNUSED(events);
	ARG_UNUSED(state);

	count_at_poll = spied_sem->count;

	return false;
}

/* Install the spy fakes of the lock and of the three release paths. */
static void spy_on_lock(struct k_sem *sem)
{
	spied_sem = sem;
	count_at_lock = COUNT_UNSET;
	count_at_release = COUNT_UNSET;
	kernel_unit_spy_on_lock(observe_lock, observe_release);
	z_pend_curr_fake.custom_fake = pend_spy;
}

#endif /* !CONFIG_KERNEL_UNIT_SEM_REAL_SCHED */

/* Put a semaphore into a known state without k_sem_init(). */
static void sem_prepare(struct k_sem *sem, unsigned int count, unsigned int limit)
{
	memset(sem, 0, sizeof(*sem));
	sem->count = count;
	sem->limit = limit;
#ifdef CONFIG_KERNEL_UNIT_SEM_REAL_SCHED
	/* The real wait queue needs its initial state. The reference fake does not. */
	z_waitq_init(&sem->wait_q);
#endif
}

#ifndef CONFIG_KERNEL_UNIT_SEM_REAL_SCHED
/*
 * Assert the lock invariant of one operation (kernel_unit_models.h) on
 * sem_lock. The check permits calls before the lock: with CONFIG_ASSERT,
 * k_sem_take() calls arch_is_in_isr() before the lock.
 */
static void assert_lock_released_once(enum kernel_unit_release how)
{
	kernel_unit_assert_lock_rule(&(const struct kernel_unit_lock_rule){
		.lock = &sem_lock, .how = how, .before_lock = kernel_unit_any_call});
}

static void sem_unit_before(void *fixture)
{
	ARG_UNUSED(fixture);

	/* The fake rules reset all fakes before this function. */
	unit_arch_irq_lock_fake.return_val = KERNEL_UNIT_IRQ_KEY;
	spied_sem = NULL;
}

ZTEST_SUITE(sem_unit, NULL, NULL, sem_unit_before, NULL, NULL);
#else
ZTEST_SUITE(sem_unit, NULL, NULL, NULL, NULL, NULL);
#endif /* !CONFIG_KERNEL_UNIT_SEM_REAL_SCHED */

#ifndef CONFIG_KERNEL_UNIT_SEM_REAL_SCHED

/*
 * Tests: Initialization. Each test is in the group of the function that it
 * tests. The design text is in that group, or in the introduction of
 * the group kernel_unit_sem, at the top of this file.
 */

/**
 * @brief k_sem_init() sets the count to the initial count and the limit to the given limit.
 *
 * @details
 * - Setup: a semaphore filled with a pattern.
 * - Action: z_impl_k_sem_init() with count 2 and limit 5.
 * - Expected: return value 0, count 2, limit 5.
 *
 * @ingroup kernel_unit_sem_k_sem_init
 * @see z_impl_k_sem_init()
 */
ZTEST(sem_unit, test_init_sets_count_and_limit)
{
	struct k_sem sem;

	memset(&sem, SEM_FILL, sizeof(sem));

	zassert_equal(z_impl_k_sem_init(&sem, 2U, 5U), 0);

	zassert_equal(sem.count, 2U);
	zassert_equal(sem.limit, 5U);
}

/**
 * @brief k_sem_init() accepts a count equal to the limit, and a limit up to K_SEM_MAX_LIMIT.
 *
 * @details
 * - Action: z_impl_k_sem_init() with count 0 and limit 1, with count 1 and
 *   limit 1, and with count and limit K_SEM_MAX_LIMIT.
 * - Expected: return value 0 each time. The count and the limit have the
 *   given values.
 *
 * @ingroup kernel_unit_sem_k_sem_init
 * @see z_impl_k_sem_init()
 */
ZTEST(sem_unit, test_init_accepts_boundary_values)
{
	struct k_sem sem;

	zassert_equal(z_impl_k_sem_init(&sem, 0U, 1U), 0);
	zassert_equal(sem.count, 0U);
	zassert_equal(sem.limit, 1U);

	zassert_equal(z_impl_k_sem_init(&sem, 1U, 1U), 0);
	zassert_equal(sem.count, 1U);
	zassert_equal(sem.limit, 1U);

	zassert_equal(z_impl_k_sem_init(&sem, K_SEM_MAX_LIMIT, K_SEM_MAX_LIMIT), 0);
	zassert_equal(sem.count, K_SEM_MAX_LIMIT);
	zassert_equal(sem.limit, K_SEM_MAX_LIMIT);
}

/**
 * @brief k_sem_init() initializes the wait queue of the semaphore.
 *
 * @details
 * - Action: z_impl_k_sem_init() with count 0 and limit 1.
 * - Expected: one call of z_waitq_init() with the wait queue of the
 *   semaphore.
 *
 * @ingroup kernel_unit_sem_k_sem_init
 * @see z_impl_k_sem_init()
 */
ZTEST(sem_unit, test_init_initializes_wait_queue)
{
	struct k_sem sem;

	zassert_equal(z_impl_k_sem_init(&sem, 0U, 1U), 0);

	zassert_equal(z_waitq_init_fake.call_count, 1);
	zassert_equal_ptr(z_waitq_init_fake.arg0_val, &sem.wait_q);
}

#ifdef CONFIG_POLL
/**
 * @brief With CONFIG_POLL, k_sem_init() makes the list of poll events empty.
 *
 * @details
 * - Setup: a semaphore filled with a pattern.
 * - Action: z_impl_k_sem_init() with count 0 and limit 1.
 * - Expected: the list @c poll_events is a valid, empty list.
 *
 * @ingroup kernel_unit_sem_k_sem_init
 * @see z_impl_k_sem_init()
 */
ZTEST(sem_unit, test_init_empties_poll_events)
{
	struct k_sem sem;

	memset(&sem, SEM_FILL, sizeof(sem));

	zassert_equal(z_impl_k_sem_init(&sem, 0U, 1U), 0);

	zassert_true(sys_dlist_is_empty(&sem.poll_events));
}
#endif /* CONFIG_POLL */

#ifdef CONFIG_USERSPACE
/**
 * @brief With CONFIG_USERSPACE, k_sem_init() marks the semaphore as an initialized kernel object.
 *
 * @details
 * - Action: z_impl_k_sem_init() with count 0 and limit 1.
 * - Expected: one call of k_object_init() with the semaphore. After this
 *   call, the object checks of the other system calls accept the
 *   semaphore.
 *
 * @ingroup kernel_unit_sem_k_sem_init
 * @see z_impl_k_sem_init()
 */
ZTEST(sem_unit, test_init_initializes_kernel_object)
{
	struct k_sem sem;

	zassert_equal(z_impl_k_sem_init(&sem, 0U, 1U), 0);

	zassert_equal(k_object_init_fake.call_count, 1);
	zassert_equal_ptr(k_object_init_fake.arg0_val, &sem);
}
#endif /* CONFIG_USERSPACE */

/**
 * @brief k_sem_init() initializes the wait queue, then the kernel object, then the object core.
 *
 * @details
 * - Action: z_impl_k_sem_init() with count 0 and limit 1.
 * - Expected calls, in this order: z_waitq_init(), k_object_init() (with
 *   CONFIG_USERSPACE), k_obj_core_init_and_link() (with
 *   CONFIG_OBJ_CORE_SEM). There are no other calls. The object core link
 *   makes the semaphore visible to other code, so it is the last step.
 *
 * @ingroup kernel_unit_sem_k_sem_init
 * @see z_impl_k_sem_init()
 */
ZTEST(sem_unit, test_init_call_order)
{
	struct k_sem sem;

	zassert_equal(z_impl_k_sem_init(&sem, 0U, 1U), 0);

	zassert_call_history(z_waitq_init, KERNEL_UNIT_IF_ENABLED(CONFIG_USERSPACE, k_object_init),
			     KERNEL_UNIT_IF_ENABLED(CONFIG_OBJ_CORE_SEM, k_obj_core_init_and_link));
}

/**
 * @brief k_sem_init() returns -EINVAL and changes nothing if the limit is 0.
 *
 * @details
 * Applies with CONFIG_RUNTIME_ERROR_CHECKS (the default CHECKIF() option).
 * - Setup: a semaphore filled with a pattern.
 * - Action: z_impl_k_sem_init() with count 0 and limit 0.
 * - Expected: return value -EINVAL. The semaphore has the pattern. No
 *   calls to the layers below.
 *
 * @ingroup kernel_unit_sem_k_sem_init
 * @see z_impl_k_sem_init()
 */
ZTEST(sem_unit, test_init_rejects_zero_limit)
{
	struct k_sem sem;
	struct k_sem before;

	if (!IS_ENABLED(CONFIG_RUNTIME_ERROR_CHECKS)) {
		ztest_test_skip();
	}

	memset(&sem, SEM_FILL, sizeof(sem));
	before = sem;

	zassert_equal(z_impl_k_sem_init(&sem, 0U, 0U), -EINVAL);

	zassert_mem_equal(&sem, &before, sizeof(sem));
	zassert_equal(kernel_unit_history_len(), 0);
}

/**
 * @brief k_sem_init() returns -EINVAL and changes nothing if the count is above the limit.
 *
 * @details
 * Applies with CONFIG_RUNTIME_ERROR_CHECKS (the default CHECKIF() option).
 * - Setup: a semaphore filled with a pattern.
 * - Action: z_impl_k_sem_init() with count 3 and limit 2.
 * - Expected: return value -EINVAL. The semaphore has the pattern. No
 *   calls to the layers below.
 *
 * @ingroup kernel_unit_sem_k_sem_init
 * @see z_impl_k_sem_init()
 */
ZTEST(sem_unit, test_init_rejects_count_above_limit)
{
	struct k_sem sem;
	struct k_sem before;

	if (!IS_ENABLED(CONFIG_RUNTIME_ERROR_CHECKS)) {
		ztest_test_skip();
	}

	memset(&sem, SEM_FILL, sizeof(sem));
	before = sem;

	zassert_equal(z_impl_k_sem_init(&sem, 3U, 2U), -EINVAL);

	zassert_mem_equal(&sem, &before, sizeof(sem));
	zassert_equal(kernel_unit_history_len(), 0);
}

/**
 * @brief With CONFIG_NO_RUNTIME_CHECKS, k_sem_init() accepts a limit of 0 and a count above the
 * limit.
 *
 * @details
 * CHECKIF() is empty, so the caller must give valid arguments.
 * - Action: z_impl_k_sem_init() with count 0 and limit 0, then with count
 *   3 and limit 2.
 * - Expected: return value 0 each time. The semaphore has the invalid
 *   count and limit. See test_give_count_above_limit_grows() for the
 *   result.
 *
 * @ingroup kernel_unit_sem_k_sem_init
 * @see z_impl_k_sem_init()
 */
ZTEST(sem_unit, test_init_no_runtime_checks_accepts_invalid)
{
	struct k_sem sem;

	if (!IS_ENABLED(CONFIG_NO_RUNTIME_CHECKS)) {
		ztest_test_skip();
	}

	zassert_equal(z_impl_k_sem_init(&sem, 0U, 0U), 0);
	zassert_equal(sem.count, 0U);
	zassert_equal(sem.limit, 0U);

	zassert_equal(z_impl_k_sem_init(&sem, 3U, 2U), 0);
	zassert_equal(sem.count, 3U);
	zassert_equal(sem.limit, 2U);
}

#ifdef CONFIG_ASSERT_ON_ERRORS
/**
 * @brief With CONFIG_ASSERT_ON_ERRORS, k_sem_init() asserts that the limit is not 0 and that the
 * count is not above the limit.
 *
 * @details
 * - Action: z_impl_k_sem_init() with count 0 and limit 0, with count 3 and
 *   limit 2, and with count 1 and limit 2.
 * - Expected: one failed assertion for each of the two invalid calls, and
 *   no failed assertion for the valid call. The assertion comes before
 *   the first change of the semaphore (z_waitq_init()).
 *
 * In the test, the assertion hook assert_post_action() returns
 * (CONFIG_ASSERT_TEST). Then k_sem_init() continues and returns 0. In a
 * real build, the hook does not return.
 *
 * @ingroup kernel_unit_sem_k_sem_init
 * @see z_impl_k_sem_init()
 */
ZTEST(sem_unit, test_init_assert_on_errors)
{
	struct k_sem sem;

	(void)z_impl_k_sem_init(&sem, 0U, 0U);
	zassert_equal(assert_post_action_fake.call_count, 1);
	zassert_called_before(assert_post_action, z_waitq_init);

	(void)z_impl_k_sem_init(&sem, 3U, 2U);
	zassert_equal(assert_post_action_fake.call_count, 2);

	zassert_equal(z_impl_k_sem_init(&sem, 1U, 2U), 0);
	zassert_equal(assert_post_action_fake.call_count, 2);
}
#endif /* CONFIG_ASSERT_ON_ERRORS */

/*
 * Tests: Give. Each test is in the group of the function that it
 * tests. The design text is in that group, or in the introduction of
 * the group kernel_unit_sem, at the top of this file.
 */

/**
 * @brief If no thread waits, k_sem_give() increments the count by one.
 *
 * @details
 * - Setup: count 0, limit 3. z_sched_wake() wakes no thread.
 * - Action: z_impl_k_sem_give() two times.
 * - Expected: count 1, then count 2. The limit does not change.
 *
 * @ingroup kernel_unit_sem_k_sem_give
 * @see z_impl_k_sem_give()
 */
ZTEST(sem_unit, test_give_increments_count)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 3U);

	z_impl_k_sem_give(&sem);
	zassert_equal(sem.count, 1U);

	z_impl_k_sem_give(&sem);
	zassert_equal(sem.count, 2U);
	zassert_equal(sem.limit, 3U);
}

/**
 * @brief k_sem_give() does not increment the count above the limit.
 *
 * @details
 * - Setup: count 3, limit 3. z_sched_wake() wakes no thread.
 * - Action: z_impl_k_sem_give().
 * - Expected: count 3. k_sem_give() has no error return, so the extra give
 *   is lost without a report.
 *
 * @ingroup kernel_unit_sem_k_sem_give
 * @see z_impl_k_sem_give()
 */
ZTEST(sem_unit, test_give_saturates_at_limit)
{
	struct k_sem sem;

	sem_prepare(&sem, 3U, 3U);

	z_impl_k_sem_give(&sem);

	zassert_equal(sem.count, 3U);
}

/**
 * @brief If a thread waits, k_sem_give() hands the semaphore to this thread and does not change the
 * count.
 *
 * @details
 * - Setup: count 0, limit 3. z_sched_wake() wakes a thread.
 * - Action: z_impl_k_sem_give().
 * - Expected: one call of z_sched_wake() with the wait queue of the
 *   semaphore, the return value 0 for the woken thread and no swap data.
 *   Thus the k_sem_take() of the woken thread returns 0. The count stays 0.
 *
 * @ingroup kernel_unit_sem_k_sem_give
 * @see z_impl_k_sem_give()
 */
ZTEST(sem_unit, test_give_hands_over_to_waiting_thread)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 3U);
	z_sched_wake_fake.return_val = true;

	z_impl_k_sem_give(&sem);

	zassert_equal(z_sched_wake_fake.call_count, 1);
	zassert_equal_ptr(z_sched_wake_fake.arg0_val, &sem.wait_q);
	zassert_equal(z_sched_wake_fake.arg1_val, 0);
	zassert_is_null(z_sched_wake_fake.arg2_val);
	zassert_equal(sem.count, 0U);
}

/**
 * @brief k_sem_give() wakes at most one thread.
 *
 * @details
 * - Setup: count 0, limit 3. z_sched_wake() wakes a thread each time
 *   (more threads wait).
 * - Action: z_impl_k_sem_give().
 * - Expected: one call of z_sched_wake().
 *
 * @ingroup kernel_unit_sem_k_sem_give
 * @see z_impl_k_sem_give()
 */
ZTEST(sem_unit, test_give_wakes_one_thread_only)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 3U);
	z_sched_wake_fake.return_val = true;

	z_impl_k_sem_give(&sem);

	zassert_equal(z_sched_wake_fake.call_count, 1);
}

/**
 * @brief Without runtime checks, k_sem_give() increments a count that is above the limit.
 *
 * @details
 * Applies with CONFIG_NO_RUNTIME_CHECKS. Only then can k_sem_init() make a
 * count above the limit (see test_init_no_runtime_checks_accepts_invalid()).
 * k_sem_give() compares the count with the limit for equality, not for
 * "less than".
 * - Setup: count 3, limit 2.
 * - Action: z_impl_k_sem_give().
 * - Expected: count 4.
 *
 * @ingroup kernel_unit_sem_k_sem_give
 * @see z_impl_k_sem_give()
 */
ZTEST(sem_unit, test_give_count_above_limit_grows)
{
	struct k_sem sem;

	if (!IS_ENABLED(CONFIG_NO_RUNTIME_CHECKS)) {
		ztest_test_skip();
	}

	zassert_equal(z_impl_k_sem_init(&sem, 3U, 2U), 0);

	z_impl_k_sem_give(&sem);

	zassert_equal(sem.count, 4U);
}

/**
 * @brief k_sem_give() increments a count of 65535 to 65536. The count has more than 16
 * bits.
 *
 * @details
 * - Setup: k_sem_init() with count 65535 (0xFFFF) and limit 0x20000. The limit is
 *   small, so that the trace stays in the integers of TLC.
 *   z_sched_wake() wakes no thread.
 * - Action: z_impl_k_sem_give().
 * - Expected: count 65536. The limit does not change. One call of
 *   z_sched_wake().
 *
 * A count type of 16 bits, or a cap at 0xFFFF, gives the count 65535 or 0.
 *
 * @ingroup kernel_unit_sem_k_sem_give
 * @see z_impl_k_sem_give()
 */
ZTEST(sem_unit, test_give_count_above_16_bits)
{
	struct k_sem sem;

	zassert_equal(z_impl_k_sem_init(&sem, 0xFFFFU, 0x20000U), 0);

	z_impl_k_sem_give(&sem);

	zassert_equal(sem.count, 0x10000U);
	zassert_equal(sem.limit, 0x20000U);
	zassert_equal(z_sched_wake_fake.call_count, 1);
}

/**
 * @brief k_sem_give() does not change a count that is equal to K_SEM_MAX_LIMIT.
 *
 * @details
 * - Setup: k_sem_init() with count and limit K_SEM_MAX_LIMIT (UINT_MAX).
 *   z_sched_wake() wakes no thread.
 * - Action: z_impl_k_sem_give().
 * - Expected: the count stays K_SEM_MAX_LIMIT. It does not wrap to 0. The
 *   limit does not change. One call of z_sched_wake().
 *
 * @ingroup kernel_unit_sem_k_sem_give
 * @see z_impl_k_sem_give()
 */
ZTEST(sem_unit, test_give_saturates_at_max_limit)
{
	struct k_sem sem;

	zassert_equal(z_impl_k_sem_init(&sem, K_SEM_MAX_LIMIT, K_SEM_MAX_LIMIT), 0);

	z_impl_k_sem_give(&sem);

	zassert_equal(sem.count, K_SEM_MAX_LIMIT);
	zassert_equal(sem.limit, K_SEM_MAX_LIMIT);
	zassert_equal(z_sched_wake_fake.call_count, 1);
}

/*
 * Tests: Take. Each test is in the group of the function that it
 * tests. The design text is in that group, or in the introduction of
 * the group kernel_unit_sem, at the top of this file.
 */

/**
 * @brief If the count is not 0, k_sem_take() decrements the count and returns 0.
 *
 * @details
 * - Setup: count 2, limit 3.
 * - Action: z_impl_k_sem_take() with K_NO_WAIT, two times.
 * - Expected: return value 0, count 1, then return value 0, count 0.
 *
 * @ingroup kernel_unit_sem_k_sem_take
 * @see z_impl_k_sem_take()
 */
ZTEST(sem_unit, test_take_decrements_count)
{
	struct k_sem sem;

	sem_prepare(&sem, 2U, 3U);

	zassert_equal(z_impl_k_sem_take(&sem, K_NO_WAIT), 0);
	zassert_equal(sem.count, 1U);

	zassert_equal(z_impl_k_sem_take(&sem, K_NO_WAIT), 0);
	zassert_equal(sem.count, 0U);
}

/**
 * @brief If the count is not 0, k_sem_take() does not wait, also if the timeout permits a wait.
 *
 * @details
 * - Setup: count 1, limit 1.
 * - Action: z_impl_k_sem_take() with K_FOREVER.
 * - Expected: return value 0, count 0. No call of z_pend_curr().
 *
 * @ingroup kernel_unit_sem_k_sem_take
 * @see z_impl_k_sem_take()
 */
ZTEST(sem_unit, test_take_available_does_not_wait)
{
	struct k_sem sem;

	sem_prepare(&sem, 1U, 1U);

	zassert_equal(z_impl_k_sem_take(&sem, K_FOREVER), 0);

	zassert_equal(sem.count, 0U);
	zassert_equal(z_pend_curr_fake.call_count, 0);
}

/**
 * @brief If the count is 0 and the timeout is K_NO_WAIT, k_sem_take() returns -EBUSY.
 *
 * @details
 * - Setup: count 0, limit 1.
 * - Action: z_impl_k_sem_take() with K_NO_WAIT.
 * - Expected: return value -EBUSY, count 0. No call of z_pend_curr().
 *
 * @ingroup kernel_unit_sem_k_sem_take
 * @see z_impl_k_sem_take()
 */
ZTEST(sem_unit, test_take_unavailable_no_wait_returns_ebusy)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 1U);

	zassert_equal(z_impl_k_sem_take(&sem, K_NO_WAIT), -EBUSY);

	zassert_equal(sem.count, 0U);
	zassert_equal(z_pend_curr_fake.call_count, 0);
}

/**
 * @brief If the count is 0 and the timeout is not K_NO_WAIT, k_sem_take() waits on the wait queue
 * with this timeout.
 *
 * @details
 * - Setup: count 0, limit 1.
 * - Action: z_impl_k_sem_take() with a timeout of 10 ticks, then with
 *   K_FOREVER.
 * - Expected: each time, one call of z_pend_curr() with the wait queue of
 *   the semaphore and the given timeout. The count stays 0.
 *
 * @ingroup kernel_unit_sem_k_sem_take
 * @see z_impl_k_sem_take()
 */
ZTEST(sem_unit, test_take_unavailable_waits)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 1U);

	(void)z_impl_k_sem_take(&sem, TEST_TIMEOUT);

	zassert_equal(z_pend_curr_fake.call_count, 1);
	zassert_equal_ptr(z_pend_curr_fake.arg2_val, &sem.wait_q);
	zassert_true(K_TIMEOUT_EQ(z_pend_curr_fake.arg3_val, TEST_TIMEOUT));

	(void)z_impl_k_sem_take(&sem, K_FOREVER);

	zassert_equal(z_pend_curr_fake.call_count, 2);
	zassert_true(K_TIMEOUT_EQ(z_pend_curr_fake.arg3_val, K_FOREVER));
	zassert_equal(sem.count, 0U);
}

/**
 * @brief After a wait, k_sem_take() returns the result of the wait without a change.
 *
 * @details
 * - Setup: count 0, limit 1. z_pend_curr() returns 0 (a k_sem_give()
 *   woke the thread), then -EAGAIN (timeout or k_sem_reset()).
 * - Action: z_impl_k_sem_take() with K_FOREVER, two times.
 * - Expected: return value 0, then -EAGAIN. The count stays 0: k_sem_give()
 *   handed the semaphore over without the count.
 *
 * @ingroup kernel_unit_sem_k_sem_take
 * @see z_impl_k_sem_take()
 */
ZTEST(sem_unit, test_take_returns_wait_result)
{
	struct k_sem sem;
	int results[] = {0, -EAGAIN};

	sem_prepare(&sem, 0U, 1U);
	SET_RETURN_SEQ(z_pend_curr, results, ARRAY_SIZE(results));

	zassert_equal(z_impl_k_sem_take(&sem, K_FOREVER), 0);
	zassert_equal(z_impl_k_sem_take(&sem, K_FOREVER), -EAGAIN);

	zassert_equal(sem.count, 0U);
}

/**
 * @brief An ISR can take a semaphore with K_NO_WAIT.
 *
 * @details
 * - Setup: arch_is_in_isr() returns true. Count 1, limit 1.
 * - Action: z_impl_k_sem_take() with K_NO_WAIT, two times.
 * - Expected: return value 0, then -EBUSY. No failed assertion (with
 *   CONFIG_ASSERT). No call of z_pend_curr().
 *
 * @ingroup kernel_unit_sem_k_sem_take
 * @see z_impl_k_sem_take()
 */
ZTEST(sem_unit, test_take_in_isr_without_wait)
{
	struct k_sem sem;

	sem_prepare(&sem, 1U, 1U);
	arch_is_in_isr_fake.return_val = true;

	zassert_equal(z_impl_k_sem_take(&sem, K_NO_WAIT), 0);
	zassert_equal(z_impl_k_sem_take(&sem, K_NO_WAIT), -EBUSY);

	zassert_equal(z_pend_curr_fake.call_count, 0);
#ifdef CONFIG_ASSERT
	zassert_equal(assert_post_action_fake.call_count, 0);
#endif
}

#ifdef CONFIG_ASSERT
/**
 * @brief With CONFIG_ASSERT, k_sem_take() asserts that only a thread gives a timeout other than
 * K_NO_WAIT.
 *
 * @details
 * - Action and expected result:
 *   - A thread calls z_impl_k_sem_take() with K_FOREVER: no failed
 *     assertion.
 *   - An ISR calls z_impl_k_sem_take() with K_NO_WAIT: no failed
 *     assertion.
 *   - An ISR calls z_impl_k_sem_take() with K_FOREVER: one failed
 *     assertion of k_sem_take(). The assertion comes before the lock of
 *     @c sem_lock.
 * - Setup of each call: count 0, limit 1. arch_is_in_isr() returns false
 *   for the call of a thread and true for the calls of an ISR.
 *
 * In the test, the assertion hook assert_post_action() returns
 * (CONFIG_ASSERT_TEST). Then k_sem_take() continues and calls
 * z_pend_curr() in the ISR. The scheduler refuses the wait with a second
 * failed assertion and a panic (see
 * test_take_in_isr_with_wait_refused_by_scheduler). In a real build, the
 * first hook does not return. Without CONFIG_ASSERT, k_sem_take() has no
 * check of its own, and only the panic of the scheduler stops the wait.
 *
 * @ingroup kernel_unit_sem_k_sem_take
 * @see z_impl_k_sem_take()
 */
ZTEST(sem_unit, test_take_asserts_isr_does_not_wait)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 1U);

	arch_is_in_isr_fake.return_val = false;
	(void)z_impl_k_sem_take(&sem, K_FOREVER);
	zassert_equal(assert_post_action_fake.call_count, 0);

	arch_is_in_isr_fake.return_val = true;
	(void)z_impl_k_sem_take(&sem, K_NO_WAIT);
	zassert_equal(assert_post_action_fake.call_count, 0);

	FFF_RESET_HISTORY();
	kernel_unit_expect_pend_refusal();
	(void)z_impl_k_sem_take(&sem, K_FOREVER);
	zassert_equal(assert_post_action_fake.call_count, 2);
	zassert_called_before(arch_is_in_isr, assert_post_action);
	zassert_called_before(assert_post_action, unit_arch_irq_lock);
	kernel_unit_assert_pend_refused();
}
#endif /* CONFIG_ASSERT */

/**
 * @brief In an ISR, a k_sem_take() that must wait reaches z_pend_curr(), and the scheduler
 * refuses it with a panic.
 *
 * @details
 * The real z_pend_curr() refuses a call from an ISR in every build, before
 * it changes a thread or a wait queue. k_sem_take() has an earlier check only
 * with CONFIG_ASSERT (see test_take_asserts_isr_does_not_wait).
 * - Setup: arch_is_in_isr() returns true. Count 0, limit 1. The test
 *   expects the refusal of z_pend_curr().
 * - Action: z_impl_k_sem_take() with K_FOREVER.
 * - Expected: one call of z_pend_curr() with @c sem_lock and the key. The
 *   scheduler refuses it with a failed assertion (with CONFIG_ASSERT) and a
 *   panic. With CONFIG_ASSERT, the assertion of k_sem_take() comes first,
 *   before the lock. The lock stays locked, no thread is woken, and the
 *   count stays 0. After the panic, the fake returns
 *   KERNEL_UNIT_PEND_REFUSED, and k_sem_take() gives this value to the
 *   caller.
 *
 * @ingroup kernel_unit_sem_k_sem_take
 * @see z_impl_k_sem_take()
 */
ZTEST(sem_unit, test_take_in_isr_with_wait_refused_by_scheduler)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 1U);
	arch_is_in_isr_fake.return_val = true;
	kernel_unit_expect_pend_refusal();

	zassert_equal(z_impl_k_sem_take(&sem, K_FOREVER), KERNEL_UNIT_PEND_REFUSED);

	kernel_unit_assert_pend_refused();
	zassert_equal(z_pend_curr_fake.call_count, 1);
	zassert_equal_ptr(z_pend_curr_fake.arg0_val, &sem_lock);
	zassert_equal((unsigned int)z_pend_curr_fake.arg1_val.key, KERNEL_UNIT_IRQ_KEY);
	zassert_equal(unit_arch_irq_unlock_fake.call_count, 0);
	zassert_equal(z_reschedule_fake.call_count, 0);
	zassert_equal(z_sched_wake_fake.call_count, 0);
	zassert_equal(sem.count, 0U);
#ifdef CONFIG_ASSERT
	zassert_equal(assert_post_action_fake.call_count, 2);
	zassert_called_before(assert_post_action, unit_arch_irq_lock);
#endif
}

/*
 * Tests: Reset. Each test is in the group of the function that it
 * tests. The design text is in that group, or in the introduction of
 * the group kernel_unit_sem, at the top of this file.
 */

/**
 * @brief k_sem_reset() sets the count to 0.
 *
 * @details
 * - Setup: count 3, limit 5. No thread waits.
 * - Action: z_impl_k_sem_reset().
 * - Expected: count 0, limit 5.
 *
 * @ingroup kernel_unit_sem_k_sem_reset
 * @see z_impl_k_sem_reset()
 */
ZTEST(sem_unit, test_reset_sets_count_to_zero)
{
	struct k_sem sem;

	sem_prepare(&sem, 3U, 5U);

	z_impl_k_sem_reset(&sem);

	zassert_equal(sem.count, 0U);
	zassert_equal(sem.limit, 5U);
}

/**
 * @brief k_sem_reset() wakes all waiting threads, and the k_sem_take() of each one returns -EAGAIN.
 *
 * @details
 * - Setup: count 0, limit 1. Three threads wait: z_sched_wake() returns
 *   true three times, then false.
 * - Action: z_impl_k_sem_reset().
 * - Expected: four calls of z_sched_wake(), each one with the wait queue of
 *   the semaphore, the return value -EAGAIN and no swap data. The count is
 *   0.
 *
 * @ingroup kernel_unit_sem_k_sem_reset
 * @see z_impl_k_sem_reset()
 */
ZTEST(sem_unit, test_reset_wakes_all_waiting_threads)
{
	struct k_sem sem;
	bool woken[] = {true, true, true, false};

	sem_prepare(&sem, 0U, 1U);
	SET_RETURN_SEQ(z_sched_wake, woken, ARRAY_SIZE(woken));

	z_impl_k_sem_reset(&sem);

	zassert_equal(z_sched_wake_fake.call_count, ARRAY_SIZE(woken));
	for (size_t i = 0; i < ARRAY_SIZE(woken); i++) {
		zassert_equal_ptr(z_sched_wake_fake.arg0_history[i], &sem.wait_q, "call %zu", i);
		zassert_equal(z_sched_wake_fake.arg1_history[i], -EAGAIN, "call %zu", i);
		zassert_is_null(z_sched_wake_fake.arg2_history[i], "call %zu", i);
	}
	zassert_equal(sem.count, 0U);
}

/*
 * Tests: Count query. Each test is in the group of the function that it
 * tests. The design text is in that group, or in the introduction of
 * the group kernel_unit_sem, at the top of this file.
 */

/**
 * @brief k_sem_count_get() returns the count and does not lock sem_lock.
 *
 * @details
 * - Setup: count 4, limit 5.
 * - Action: z_impl_k_sem_count_get().
 * - Expected: return value 4. No calls to the layers below.
 *
 * @ingroup kernel_unit_sem_k_sem_count_get
 * @see z_impl_k_sem_count_get()
 */
ZTEST(sem_unit, test_count_get_returns_count_without_lock)
{
	struct k_sem sem;

	sem_prepare(&sem, 4U, 5U);

	zassert_equal(z_impl_k_sem_count_get(&sem), 4U);

	zassert_equal(kernel_unit_history_len(), 0);
}

/*
 * Tests: Poll events. Each test is in the group of the function that it
 * tests. The design text is in that group, or in the introduction of
 * the group kernel_unit_sem, at the top of this file.
 */

#ifdef CONFIG_POLL
/**
 * @brief With CONFIG_POLL, k_sem_give() signals the poll events after it increments the count.
 *
 * @details
 * - Setup: count 0, limit 3. No thread waits.
 * - Action: z_impl_k_sem_give().
 * - Expected: one call of z_handle_obj_poll_events() with the poll events
 *   of the semaphore and K_POLL_STATE_SEM_AVAILABLE. At this call, the
 *   count is 1. Thus a polling thread that wakes finds the semaphore
 *   available.
 *
 * @ingroup kernel_unit_sem_k_sem_give
 * @see z_impl_k_sem_give()
 * @see sem_handle_poll_events()
 */
ZTEST(sem_unit, test_poll_give_signals_after_increment)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 3U);
	spied_sem = &sem;
	count_at_poll = COUNT_UNSET;
	z_handle_obj_poll_events_fake.custom_fake = poll_spy;

	z_impl_k_sem_give(&sem);

	zassert_equal(z_handle_obj_poll_events_fake.call_count, 1);
	zassert_equal_ptr(z_handle_obj_poll_events_fake.arg0_val, &sem.poll_events);
	zassert_equal(z_handle_obj_poll_events_fake.arg1_val, K_POLL_STATE_SEM_AVAILABLE);
	zassert_equal(count_at_poll, 1U);
}

/**
 * @brief With CONFIG_POLL, k_sem_reset() does not signal the poll events.
 *
 * @details
 * After a reset the count is 0 and no token is available. Thus a polling
 * thread must stay pending.
 * - Setup: count 2, limit 3. No thread waits.
 * - Action: z_impl_k_sem_reset().
 * - Expected: no call of z_handle_obj_poll_events(). The count is 0.
 *
 * @ingroup kernel_unit_sem_k_sem_reset
 * @see z_impl_k_sem_reset()
 * @see sem_handle_poll_events()
 */
ZTEST(sem_unit, test_poll_reset_does_not_signal)
{
	struct k_sem sem;

	sem_prepare(&sem, 2U, 3U);

	z_impl_k_sem_reset(&sem);

	zassert_equal(z_handle_obj_poll_events_fake.call_count, 0);
	zassert_equal(sem.count, 0U);
}
#endif /* CONFIG_POLL */

/**
 * @brief With CONFIG_POLL, k_sem_give() signals the poll events also if the count is at the limit.
 *
 * @details
 * - Setup: count 3, limit 3. No thread waits.
 * - Action: z_impl_k_sem_give().
 * - Expected: count 3. One call of z_handle_obj_poll_events(), although
 *   the count did not change.
 *
 * @ingroup kernel_unit_sem_k_sem_give
 * @see z_impl_k_sem_give()
 */
ZTEST(sem_unit, test_poll_give_signals_at_limit)
{
	struct k_sem sem;

	if (!IS_ENABLED(CONFIG_POLL)) {
		ztest_test_skip();
	}

	sem_prepare(&sem, 3U, 3U);

	z_impl_k_sem_give(&sem);

	zassert_equal(sem.count, 3U);
	zassert_equal(z_handle_obj_poll_events_fake.call_count, 1);
}

/**
 * @brief If k_sem_give() wakes a waiting thread, it does not signal the poll events.
 *
 * @details
 * The woken thread gets the semaphore, so the semaphore does not become
 * available for a polling thread.
 * - Setup: count 0, limit 3. z_sched_wake() wakes a thread.
 * - Action: z_impl_k_sem_give().
 * - Expected: no call of z_handle_obj_poll_events().
 *
 * @ingroup kernel_unit_sem_k_sem_give
 * @see z_impl_k_sem_give()
 */
ZTEST(sem_unit, test_poll_give_no_signal_after_wake)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 3U);
	z_sched_wake_fake.return_val = true;

	z_impl_k_sem_give(&sem);

	zassert_equal(z_handle_obj_poll_events_fake.call_count, 0);
}

/**
 * @brief With CONFIG_POLL, k_sem_reset() does not signal the poll events also if it woke waiting
 * threads.
 *
 * @details
 * This is the same as k_sem_give(), see test_poll_give_no_signal_after_wake(),
 * but for a different reason: a reset leaves no token.
 * - Setup: count 0, limit 1. One thread waits: z_sched_wake() returns
 *   true, then false.
 * - Action: z_impl_k_sem_reset().
 * - Expected: two calls of z_sched_wake(), no call of
 *   z_handle_obj_poll_events().
 *
 * @ingroup kernel_unit_sem_k_sem_reset
 * @see z_impl_k_sem_reset()
 */
ZTEST(sem_unit, test_poll_reset_after_wake_does_not_signal)
{
	struct k_sem sem;
	bool woken[] = {true, false};

	if (!IS_ENABLED(CONFIG_POLL)) {
		ztest_test_skip();
	}

	sem_prepare(&sem, 0U, 1U);
	SET_RETURN_SEQ(z_sched_wake, woken, ARRAY_SIZE(woken));

	z_impl_k_sem_reset(&sem);

	zassert_equal(z_sched_wake_fake.call_count, 2);
	zassert_equal(z_handle_obj_poll_events_fake.call_count, 0);
}

#ifndef CONFIG_POLL
/**
 * @brief Without CONFIG_POLL, k_sem_give() and k_sem_reset() do not call the poll subsystem.
 *
 * @details
 * - Setup: count 0, limit 3. No thread waits.
 * - Action: z_impl_k_sem_give(), then z_impl_k_sem_reset().
 * - Expected: no call of z_handle_obj_poll_events(). The static function
 *   sem_handle_poll_events() returns false.
 *
 * @ingroup kernel_unit_sem_k_sem_give
 * @see z_impl_k_sem_give()
 * @see z_impl_k_sem_reset()
 * @see sem_handle_poll_events()
 */
ZTEST(sem_unit, test_poll_not_called_without_config)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 3U);

	z_impl_k_sem_give(&sem);
	z_impl_k_sem_reset(&sem);

	zassert_equal(z_handle_obj_poll_events_fake.call_count, 0);
	zassert_false(sem_handle_poll_events(&sem));
}
#endif /* !CONFIG_POLL */

/*
 * Tests: Locking. Each test is in the group of the function that it
 * tests. The design text is in that group, or in the introduction of
 * the group kernel_unit_sem, at the top of this file.
 */

/**
 * @brief If k_sem_give() makes no thread ready, it releases sem_lock with k_spin_unlock().
 *
 * @details
 * - Setup: count 0, limit 3. No thread waits. No polling thread becomes
 *   ready.
 * - Action: z_impl_k_sem_give().
 * - Expected calls: arch_irq_lock(), z_sched_wake(),
 *   z_handle_obj_poll_events() (with CONFIG_POLL), arch_irq_unlock() with
 *   the key. No reschedule.
 *
 * @ingroup kernel_unit_sem_k_sem_give
 * @see z_impl_k_sem_give()
 */
ZTEST(sem_unit, test_lock_give_no_ready_thread_unlocks)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 3U);

	z_impl_k_sem_give(&sem);

	zassert_call_history(unit_arch_irq_lock, z_sched_wake,
			     KERNEL_UNIT_IF_ENABLED(CONFIG_POLL, z_handle_obj_poll_events),
			     unit_arch_irq_unlock);
	assert_lock_released_once(KERNEL_UNIT_RELEASED_BY_UNLOCK);
}

/**
 * @brief If k_sem_give() wakes a thread, it releases sem_lock with z_reschedule().
 *
 * @details
 * - Setup: count 0, limit 3. z_sched_wake() wakes a thread.
 * - Action: z_impl_k_sem_give().
 * - Expected calls: arch_irq_lock(), z_sched_wake(), z_reschedule() with
 *   @c sem_lock and the key.
 *
 * @ingroup kernel_unit_sem_k_sem_give
 * @see z_impl_k_sem_give()
 */
ZTEST(sem_unit, test_lock_give_wake_reschedules)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 3U);
	z_sched_wake_fake.return_val = true;

	z_impl_k_sem_give(&sem);

	zassert_call_history(unit_arch_irq_lock, z_sched_wake, z_reschedule);
	assert_lock_released_once(KERNEL_UNIT_RELEASED_BY_RESCHEDULE);
}

/**
 * @brief With CONFIG_POLL, if k_sem_give() makes a polling thread ready, it releases sem_lock with
 * z_reschedule().
 *
 * @details
 * - Setup: count 0, limit 3. No thread waits.
 *   z_handle_obj_poll_events() returns true.
 * - Action: z_impl_k_sem_give().
 * - Expected calls: arch_irq_lock(), z_sched_wake(),
 *   z_handle_obj_poll_events(), z_reschedule() with @c sem_lock and the
 *   key. The count is 1.
 *
 * @ingroup kernel_unit_sem_k_sem_give
 * @see z_impl_k_sem_give()
 */
ZTEST(sem_unit, test_lock_give_poll_ready_reschedules)
{
	struct k_sem sem;

	if (!IS_ENABLED(CONFIG_POLL)) {
		ztest_test_skip();
	}

	sem_prepare(&sem, 0U, 3U);
	z_handle_obj_poll_events_fake.return_val = true;

	z_impl_k_sem_give(&sem);

	zassert_call_history(unit_arch_irq_lock, z_sched_wake, z_handle_obj_poll_events,
			     z_reschedule);
	assert_lock_released_once(KERNEL_UNIT_RELEASED_BY_RESCHEDULE);
	zassert_equal(sem.count, 1U);
}

/**
 * @brief If the count is not 0, k_sem_take() releases sem_lock with k_spin_unlock().
 *
 * @details
 * - Setup: count 1, limit 1.
 * - Action: z_impl_k_sem_take() with K_FOREVER.
 * - Expected calls: arch_is_in_isr() (with CONFIG_ASSERT), arch_irq_lock(),
 *   arch_irq_unlock() with the key.
 *
 * @ingroup kernel_unit_sem_k_sem_take
 * @see z_impl_k_sem_take()
 */
ZTEST(sem_unit, test_lock_take_available_unlocks)
{
	struct k_sem sem;

	sem_prepare(&sem, 1U, 1U);

	zassert_equal(z_impl_k_sem_take(&sem, K_FOREVER), 0);

	zassert_call_history(KERNEL_UNIT_IF_ENABLED(CONFIG_ASSERT, arch_is_in_isr),
			     unit_arch_irq_lock, unit_arch_irq_unlock);
	assert_lock_released_once(KERNEL_UNIT_RELEASED_BY_UNLOCK);
}

/**
 * @brief If k_sem_take() returns -EBUSY, it releases sem_lock with k_spin_unlock().
 *
 * @details
 * - Setup: count 0, limit 1.
 * - Action: z_impl_k_sem_take() with K_NO_WAIT.
 * - Expected calls: arch_is_in_isr() (with CONFIG_ASSERT), arch_irq_lock(),
 *   arch_irq_unlock() with the key.
 *
 * @ingroup kernel_unit_sem_k_sem_take
 * @see z_impl_k_sem_take()
 */
ZTEST(sem_unit, test_lock_take_busy_unlocks)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 1U);

	zassert_equal(z_impl_k_sem_take(&sem, K_NO_WAIT), -EBUSY);

	zassert_call_history(KERNEL_UNIT_IF_ENABLED(CONFIG_ASSERT, arch_is_in_isr),
			     unit_arch_irq_lock, unit_arch_irq_unlock);
	assert_lock_released_once(KERNEL_UNIT_RELEASED_BY_UNLOCK);
}

/**
 * @brief If k_sem_take() waits, z_pend_curr() releases sem_lock, and k_sem_take() does not release
 * it again.
 *
 * @details
 * - Setup: count 0, limit 1.
 * - Action: z_impl_k_sem_take() with K_FOREVER.
 * - Expected calls: arch_is_in_isr() (with CONFIG_ASSERT), arch_irq_lock(),
 *   z_pend_curr() with @c sem_lock and the key. No arch_irq_unlock() after
 *   the wait.
 *
 * @ingroup kernel_unit_sem_k_sem_take
 * @see z_impl_k_sem_take()
 */
ZTEST(sem_unit, test_lock_take_wait_hands_lock_to_pend)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 1U);

	(void)z_impl_k_sem_take(&sem, K_FOREVER);

	zassert_call_history(KERNEL_UNIT_IF_ENABLED(CONFIG_ASSERT, arch_is_in_isr),
			     unit_arch_irq_lock, z_pend_curr);
	assert_lock_released_once(KERNEL_UNIT_RELEASED_BY_PEND);
}

/**
 * @brief If k_sem_reset() makes no thread ready, it releases sem_lock with k_spin_unlock().
 *
 * @details
 * - Setup: count 2, limit 3. No thread waits.
 * - Action: z_impl_k_sem_reset().
 * - Expected calls: arch_irq_lock(), z_sched_wake(), arch_irq_unlock() with
 *   the key. No call of z_handle_obj_poll_events(), also with CONFIG_POLL.
 *
 * @ingroup kernel_unit_sem_k_sem_reset
 * @see z_impl_k_sem_reset()
 */
ZTEST(sem_unit, test_lock_reset_no_ready_thread_unlocks)
{
	struct k_sem sem;

	sem_prepare(&sem, 2U, 3U);

	z_impl_k_sem_reset(&sem);

	zassert_call_history(unit_arch_irq_lock, z_sched_wake, unit_arch_irq_unlock);
	assert_lock_released_once(KERNEL_UNIT_RELEASED_BY_UNLOCK);
}

/**
 * @brief If k_sem_reset() wakes threads, it releases sem_lock once with z_reschedule() after the
 * last wake.
 *
 * @details
 * - Setup: count 0, limit 1. Two threads wait: z_sched_wake() returns
 *   true two times, then false.
 * - Action: z_impl_k_sem_reset().
 * - Expected calls: arch_irq_lock(), z_sched_wake() three times,
 *   z_reschedule() with @c sem_lock and the key. All wakes occur under one
 *   lock, so no thread runs before all threads are woken.
 *
 * @ingroup kernel_unit_sem_k_sem_reset
 * @see z_impl_k_sem_reset()
 */
ZTEST(sem_unit, test_lock_reset_wake_reschedules)
{
	struct k_sem sem;
	bool woken[] = {true, true, false};

	sem_prepare(&sem, 0U, 1U);
	SET_RETURN_SEQ(z_sched_wake, woken, ARRAY_SIZE(woken));

	z_impl_k_sem_reset(&sem);

	zassert_call_history(unit_arch_irq_lock, z_sched_wake, z_sched_wake, z_sched_wake,
			     z_reschedule);
	assert_lock_released_once(KERNEL_UNIT_RELEASED_BY_RESCHEDULE);
}

/**
 * @brief With CONFIG_POLL, k_sem_reset() does not call the poll subsystem, so it releases sem_lock
 * with k_spin_unlock() even if a poll event would make a thread ready.
 *
 * @details
 * - Setup: count 2, limit 3. No thread waits.
 *   z_handle_obj_poll_events() would return true.
 * - Action: z_impl_k_sem_reset().
 * - Expected calls: arch_irq_lock(), z_sched_wake(), arch_irq_unlock() with
 *   the key. No call of z_handle_obj_poll_events() and no call of
 *   z_reschedule().
 *
 * @ingroup kernel_unit_sem_k_sem_reset
 * @see z_impl_k_sem_reset()
 */
ZTEST(sem_unit, test_lock_reset_poll_ready_does_not_reschedule)
{
	struct k_sem sem;

	if (!IS_ENABLED(CONFIG_POLL)) {
		ztest_test_skip();
	}

	sem_prepare(&sem, 2U, 3U);
	z_handle_obj_poll_events_fake.return_val = true;

	z_impl_k_sem_reset(&sem);

	zassert_call_history(unit_arch_irq_lock, z_sched_wake, unit_arch_irq_unlock);
	assert_lock_released_once(KERNEL_UNIT_RELEASED_BY_UNLOCK);
}

/**
 * @brief k_sem_give(), k_sem_take() and k_sem_reset() change the count only while they hold
 * sem_lock.
 *
 * @details
 * Spy fakes record the count at the lock and at the release of the lock.
 * - k_sem_give(), count 1, limit 3: count 1 at the lock, 2 at the release.
 * - k_sem_take(), count 2, K_NO_WAIT: count 2 at the lock, 1 at the
 *   release.
 * - k_sem_reset(), count 1: count 1 at the lock, 0 at the release.
 * - Expected: the count after the operation is the count at the release.
 *
 * @ingroup kernel_unit_sem_k_sem_give
 * @see z_impl_k_sem_give()
 * @see z_impl_k_sem_take()
 * @see z_impl_k_sem_reset()
 */
ZTEST(sem_unit, test_lock_protects_count)
{
	struct k_sem sem;

	sem_prepare(&sem, 1U, 3U);
	spy_on_lock(&sem);

	z_impl_k_sem_give(&sem);
	zassert_equal(count_at_lock, 1U);
	zassert_equal(count_at_release, 2U);
	zassert_equal(sem.count, count_at_release);

	zassert_equal(z_impl_k_sem_take(&sem, K_NO_WAIT), 0);
	zassert_equal(count_at_lock, 2U);
	zassert_equal(count_at_release, 1U);
	zassert_equal(sem.count, count_at_release);

	z_impl_k_sem_reset(&sem);
	zassert_equal(count_at_lock, 1U);
	zassert_equal(count_at_release, 0U);
	zassert_equal(sem.count, count_at_release);
}

/*
 * The lock spy (the test of the grain assumption). In a test with one thread,
 * no other actor changes the count between a read of the count and the
 * lock, so a read before the lock gives the same value as a read under the
 * lock. The spy at the lock writes a new count, as if another actor ran
 * just before the lock. A unit that reads the count before the lock then
 * uses the old value, and the result is wrong.
 */
static unsigned int count_written_at_lock;

static void change_count_at_lock(void)
{
	spied_sem->count = count_written_at_lock;
}

/* Install the lock spy: at the lock, the count of @p sem becomes @p count. */
static void spy_changes_count_at_lock(struct k_sem *sem, unsigned int count)
{
	spied_sem = sem;
	count_written_at_lock = count;
	kernel_unit_spy_on_lock(change_count_at_lock, NULL);
	z_reschedule_fake.custom_fake = NULL;
}

/**
 * @brief k_sem_give() reads the count only while it holds sem_lock.
 *
 * @details
 * The coarse model of the semaphore (KSem) makes each call one step. This is
 * correct only if the call reads the count after the lock.
 * - Setup: count 1, limit 3, no waiting thread. The lock spy changes the
 *   count to 2 at the lock (another actor gave just before the lock).
 * - Action: z_impl_k_sem_give().
 * - Expected: the count is 3: the increment of the count at the lock. A
 *   read of the count before the lock gives 2.
 *
 * @ingroup kernel_unit_sem_k_sem_give
 * @see z_impl_k_sem_give()
 */
ZTEST(sem_unit, test_lock_spy_give_reads_count_under_lock)
{
	struct k_sem sem;

	sem_prepare(&sem, 1U, 3U);
	spy_changes_count_at_lock(&sem, 2U);

	z_impl_k_sem_give(&sem);

	zassert_equal(sem.count, 3U);
}

/**
 * @brief k_sem_give() compares the count with the limit only while it holds sem_lock.
 *
 * @details
 * - Setup: count 1, limit 3, no waiting thread. The lock spy changes the
 *   count to 3, the limit, at the lock.
 * - Action: z_impl_k_sem_give().
 * - Expected: the count stays 3. A comparison with the count before the
 *   lock gives 2 (a lost give of the other actor).
 *
 * @ingroup kernel_unit_sem_k_sem_give
 * @see z_impl_k_sem_give()
 */
ZTEST(sem_unit, test_lock_spy_give_limit_under_lock)
{
	struct k_sem sem;

	sem_prepare(&sem, 1U, 3U);
	spy_changes_count_at_lock(&sem, 3U);

	z_impl_k_sem_give(&sem);

	zassert_equal(sem.count, 3U);
}

/**
 * @brief k_sem_take() reads the count only while it holds sem_lock.
 *
 * @details
 * - Setup: count 1, limit 1. The lock spy changes the count to 0 at the
 *   lock (another actor took the semaphore just before the lock).
 * - Action: z_impl_k_sem_take() with K_NO_WAIT.
 * - Expected: return value -EBUSY, the count stays 0. A read of the count
 *   before the lock takes a semaphore that is not there.
 *
 * @ingroup kernel_unit_sem_k_sem_take
 * @see z_impl_k_sem_take()
 */
ZTEST(sem_unit, test_lock_spy_take_reads_count_under_lock)
{
	struct k_sem sem;

	sem_prepare(&sem, 1U, 1U);
	spy_changes_count_at_lock(&sem, 0U);

	zassert_equal(z_impl_k_sem_take(&sem, K_NO_WAIT), -EBUSY);
	zassert_equal(sem.count, 0U);
}

/**
 * @brief k_sem_take() decides to wait only while it holds sem_lock.
 *
 * @details
 * - Setup: count 0, limit 1. The lock spy changes the count to 1 at the
 *   lock (another actor gave just before the lock).
 * - Action: z_impl_k_sem_take() with K_FOREVER.
 * - Expected: return value 0 without a wait (no call of z_pend_curr()), the
 *   count is 0. A decision on the count before the lock waits while the
 *   semaphore is available.
 *
 * @ingroup kernel_unit_sem_k_sem_take
 * @see z_impl_k_sem_take()
 */
ZTEST(sem_unit, test_lock_spy_take_wait_decided_under_lock)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 1U);
	spy_changes_count_at_lock(&sem, 1U);

	zassert_equal(z_impl_k_sem_take(&sem, K_FOREVER), 0);
	zassert_equal(z_pend_curr_fake.call_count, 0);
	zassert_equal(sem.count, 0U);
}

/**
 * @brief All semaphores use the same lock, sem_lock.
 *
 * @details
 * - Setup: two semaphores, both with count 0 and limit 1. z_sched_wake()
 *   wakes a thread.
 * - Action: z_impl_k_sem_give() on the first semaphore, then
 *   z_impl_k_sem_take() with K_FOREVER on the second semaphore.
 * - Expected: z_reschedule() and z_pend_curr() get the address of
 *   @c sem_lock both times, and the wait queue of the correct semaphore.
 *
 * @ingroup kernel_unit_sem_k_sem_give
 * @see z_impl_k_sem_give()
 * @see z_impl_k_sem_take()
 */
ZTEST(sem_unit, test_lock_shared_by_all_semaphores)
{
	struct k_sem sem_a;
	struct k_sem sem_b;

	sem_prepare(&sem_a, 0U, 1U);
	sem_prepare(&sem_b, 0U, 1U);
	z_sched_wake_fake.return_val = true;

	z_impl_k_sem_give(&sem_a);
	(void)z_impl_k_sem_take(&sem_b, K_FOREVER);

	zassert_equal_ptr(z_sched_wake_fake.arg0_val, &sem_a.wait_q);
	zassert_equal_ptr(z_reschedule_fake.arg0_val, &sem_lock);
	zassert_equal_ptr(z_pend_curr_fake.arg0_val, &sem_lock);
	zassert_equal_ptr(z_pend_curr_fake.arg2_val, &sem_b.wait_q);
}

/**
 * @brief k_sem_init() does not lock sem_lock.
 *
 * @details
 * Until k_sem_init() returns, only the caller uses the semaphore. Thus the
 * caller must not initialize a semaphore that other threads use.
 * - Action: z_impl_k_sem_init() with count 0 and limit 1.
 * - Expected: no call of arch_irq_lock() and arch_irq_unlock().
 *
 * @ingroup kernel_unit_sem_k_sem_init
 * @see z_impl_k_sem_init()
 */
ZTEST(sem_unit, test_lock_not_used_by_init)
{
	struct k_sem sem;

	zassert_equal(z_impl_k_sem_init(&sem, 0U, 1U), 0);

	zassert_equal(unit_arch_irq_lock_fake.call_count, 0);
	zassert_equal(unit_arch_irq_unlock_fake.call_count, 0);
}

#ifdef CONFIG_SPIN_VALIDATE
/**
 * @brief With CONFIG_SPIN_VALIDATE, the spinlock validation sees sem_lock on lock and on unlock.
 *
 * @details
 * The validation is part of k_spin_lock() and k_spin_unlock()
 * (@c zephyr/spinlock.h). It shows that the lock and the release use the
 * same spinlock.
 * - Setup: count 0, limit 3. No thread waits.
 * - Action: z_impl_k_sem_give().
 * - Expected: z_spin_lock_valid(), z_spin_lock_set_owner() and
 *   z_spin_unlock_valid() each get the address of @c sem_lock once.
 *
 * @ingroup kernel_unit_sem_k_sem_give
 * @see z_impl_k_sem_give()
 */
ZTEST(sem_unit, test_lock_validation_sees_sem_lock)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 3U);

	z_impl_k_sem_give(&sem);

	zassert_equal(z_spin_lock_valid_fake.call_count, 1);
	zassert_equal_ptr(z_spin_lock_valid_fake.arg0_val, &sem_lock);
	zassert_equal(z_spin_lock_set_owner_fake.call_count, 1);
	zassert_equal_ptr(z_spin_lock_set_owner_fake.arg0_val, &sem_lock);
	zassert_equal(z_spin_unlock_valid_fake.call_count, 1);
	zassert_equal_ptr(z_spin_unlock_valid_fake.arg0_val, &sem_lock);
}
#endif /* CONFIG_SPIN_VALIDATE */

#ifdef CONFIG_USERSPACE
/*
 * Tests: System call verification. Each test is in the group of the function that it
 * tests. The design text is in that group, or in the introduction of
 * the group kernel_unit_sem, at the top of this file.
 */

static unsigned int count_at_oops;

/* Spy unit_syscall_oops(): record the count at the oops, and return. */
static void oops_spy(void)
{
	count_at_oops = spied_sem->count;
}

/* Assert one object check of sem with the type K_OBJ_SEM and init state, and no oops. */
static void assert_object_check(struct k_sem *sem, enum _obj_init_check init)
{
	kernel_unit_assert_object_check(sem, K_OBJ_SEM, init);
}

/* Make the object check fail and record the count at the oops. */
static void fail_object_check(struct k_sem *sem)
{
	kernel_unit_fail_object_check();
	spied_sem = sem;
	count_at_oops = COUNT_UNSET;
	unit_syscall_oops_fake.custom_fake = oops_spy;
}

/**
 * @brief z_vrfy_k_sem_init() checks that the pointer is a semaphore object, initialized or not, and
 * then calls z_impl_k_sem_init().
 *
 * @details
 * - Setup: the object check passes.
 * - Action: z_vrfy_k_sem_init() with count 1 and limit 2.
 * - Expected: k_object_find() and k_object_validation_check() with the
 *   semaphore, K_OBJ_SEM and _OBJ_INIT_ANY, before z_waitq_init(). No oops.
 *   Return value 0, count 1, limit 2.
 *
 * @ingroup kernel_unit_sem_k_sem_init
 * @see z_vrfy_k_sem_init()
 */
ZTEST(sem_unit, test_syscall_init_checks_any_object)
{
	struct k_sem sem;

	k_object_find_fake.return_val = &kernel_unit_kobject;

	zassert_equal(z_vrfy_k_sem_init(&sem, 1U, 2U), 0);

	assert_object_check(&sem, _OBJ_INIT_ANY);
	zassert_called_before(k_object_validation_check, z_waitq_init);
	zassert_equal(sem.count, 1U);
	zassert_equal(sem.limit, 2U);
}

/**
 * @brief If the object check fails, z_vrfy_k_sem_init() raises an oops before it changes the
 * semaphore.
 *
 * @details
 * - Setup: a semaphore filled with a pattern. The object check fails.
 * - Action: z_vrfy_k_sem_init() with count 1 and limit 2.
 * - Expected: one oops. At the oops, the count has the pattern. The oops
 *   comes before z_waitq_init().
 *
 * @ingroup kernel_unit_sem_k_sem_init
 * @see z_vrfy_k_sem_init()
 */
ZTEST(sem_unit, test_syscall_init_oops_on_bad_object)
{
	struct k_sem sem;

	memset(&sem, SEM_FILL, sizeof(sem));
	fail_object_check(&sem);

	(void)z_vrfy_k_sem_init(&sem, 1U, 2U);

	zassert_equal(unit_syscall_oops_fake.call_count, 1);
	zassert_equal(count_at_oops, SEM_FILL_UINT);
	zassert_called_before(unit_syscall_oops, z_waitq_init);
}

/**
 * @brief z_vrfy_k_sem_give() checks that the pointer is an initialized semaphore object, and then
 * calls z_impl_k_sem_give().
 *
 * @details
 * - Setup: count 0, limit 1. The object check passes.
 * - Action: z_vrfy_k_sem_give().
 * - Expected: k_object_find() and k_object_validation_check() with the
 *   semaphore, K_OBJ_SEM and _OBJ_INIT_TRUE, before the lock. No oops.
 *   Count 1.
 *
 * @ingroup kernel_unit_sem_k_sem_give
 * @see z_vrfy_k_sem_give()
 */
ZTEST(sem_unit, test_syscall_give_checks_initialized_object)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 1U);
	k_object_find_fake.return_val = &kernel_unit_kobject;

	z_vrfy_k_sem_give(&sem);

	assert_object_check(&sem, _OBJ_INIT_TRUE);
	zassert_called_before(k_object_validation_check, unit_arch_irq_lock);
	zassert_equal(sem.count, 1U);
}

/**
 * @brief If the object check fails, z_vrfy_k_sem_give() raises an oops before it locks the
 * semaphore.
 *
 * @details
 * - Setup: count 0, limit 1. The object check fails.
 * - Action: z_vrfy_k_sem_give().
 * - Expected: one oops. At the oops, the count is 0. The oops comes before
 *   the lock of @c sem_lock.
 *
 * @ingroup kernel_unit_sem_k_sem_give
 * @see z_vrfy_k_sem_give()
 */
ZTEST(sem_unit, test_syscall_give_oops_on_bad_object)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 1U);
	fail_object_check(&sem);

	z_vrfy_k_sem_give(&sem);

	zassert_equal(unit_syscall_oops_fake.call_count, 1);
	zassert_equal(count_at_oops, 0U);
	zassert_called_before(unit_syscall_oops, unit_arch_irq_lock);
}

/**
 * @brief z_vrfy_k_sem_take() checks that the pointer is an initialized semaphore object, and then
 * calls z_impl_k_sem_take() with the same timeout.
 *
 * @details
 * - Setup: count 0, limit 1. The object check passes. z_pend_curr()
 *   returns -EAGAIN.
 * - Action: z_vrfy_k_sem_take() with a timeout of 10 ticks.
 * - Expected: k_object_find() and k_object_validation_check() with the
 *   semaphore, K_OBJ_SEM and _OBJ_INIT_TRUE, before the lock. No oops.
 *   z_pend_curr() gets the timeout. Return value -EAGAIN.
 *
 * @ingroup kernel_unit_sem_k_sem_take
 * @see z_vrfy_k_sem_take()
 */
ZTEST(sem_unit, test_syscall_take_checks_initialized_object)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 1U);
	k_object_find_fake.return_val = &kernel_unit_kobject;
	z_pend_curr_fake.return_val = -EAGAIN;

	zassert_equal(z_vrfy_k_sem_take(&sem, TEST_TIMEOUT), -EAGAIN);

	assert_object_check(&sem, _OBJ_INIT_TRUE);
	zassert_called_before(k_object_validation_check, unit_arch_irq_lock);
	zassert_true(K_TIMEOUT_EQ(z_pend_curr_fake.arg3_val, TEST_TIMEOUT));
}

/**
 * @brief If the object check fails, z_vrfy_k_sem_take() raises an oops before it locks the
 * semaphore.
 *
 * @details
 * - Setup: count 1, limit 1. The object check fails.
 * - Action: z_vrfy_k_sem_take() with K_NO_WAIT.
 * - Expected: one oops. At the oops, the count is 1. The oops comes before
 *   the lock of @c sem_lock.
 *
 * @ingroup kernel_unit_sem_k_sem_take
 * @see z_vrfy_k_sem_take()
 */
ZTEST(sem_unit, test_syscall_take_oops_on_bad_object)
{
	struct k_sem sem;

	sem_prepare(&sem, 1U, 1U);
	fail_object_check(&sem);

	(void)z_vrfy_k_sem_take(&sem, K_NO_WAIT);

	zassert_equal(unit_syscall_oops_fake.call_count, 1);
	zassert_equal(count_at_oops, 1U);
	zassert_called_before(unit_syscall_oops, unit_arch_irq_lock);
}

/**
 * @brief z_vrfy_k_sem_reset() checks that the pointer is an initialized semaphore object, and then
 * calls z_impl_k_sem_reset().
 *
 * @details
 * - Setup: count 2, limit 3. The object check passes.
 * - Action: z_vrfy_k_sem_reset().
 * - Expected: k_object_find() and k_object_validation_check() with the
 *   semaphore, K_OBJ_SEM and _OBJ_INIT_TRUE, before the lock. No oops.
 *   Count 0.
 *
 * @ingroup kernel_unit_sem_k_sem_reset
 * @see z_vrfy_k_sem_reset()
 */
ZTEST(sem_unit, test_syscall_reset_checks_initialized_object)
{
	struct k_sem sem;

	sem_prepare(&sem, 2U, 3U);
	k_object_find_fake.return_val = &kernel_unit_kobject;

	z_vrfy_k_sem_reset(&sem);

	assert_object_check(&sem, _OBJ_INIT_TRUE);
	zassert_called_before(k_object_validation_check, unit_arch_irq_lock);
	zassert_equal(sem.count, 0U);
}

/**
 * @brief If the object check fails, z_vrfy_k_sem_reset() raises an oops before it locks the
 * semaphore.
 *
 * @details
 * - Setup: count 2, limit 3. The object check fails.
 * - Action: z_vrfy_k_sem_reset().
 * - Expected: one oops. At the oops, the count is 2. The oops comes before
 *   the lock of @c sem_lock.
 *
 * @ingroup kernel_unit_sem_k_sem_reset
 * @see z_vrfy_k_sem_reset()
 */
ZTEST(sem_unit, test_syscall_reset_oops_on_bad_object)
{
	struct k_sem sem;

	sem_prepare(&sem, 2U, 3U);
	fail_object_check(&sem);

	z_vrfy_k_sem_reset(&sem);

	zassert_equal(unit_syscall_oops_fake.call_count, 1);
	zassert_equal(count_at_oops, 2U);
	zassert_called_before(unit_syscall_oops, unit_arch_irq_lock);
}

/**
 * @brief z_vrfy_k_sem_count_get() checks that the pointer is an initialized semaphore object, and
 * then returns the count.
 *
 * @details
 * - Setup: count 4, limit 5. The object check passes.
 * - Action: z_vrfy_k_sem_count_get().
 * - Expected: k_object_find() and k_object_validation_check() with the
 *   semaphore, K_OBJ_SEM and _OBJ_INIT_TRUE. No oops. Return value 4.
 *
 * @ingroup kernel_unit_sem_k_sem_count_get
 * @see z_vrfy_k_sem_count_get()
 */
ZTEST(sem_unit, test_syscall_count_get_checks_initialized_object)
{
	struct k_sem sem;

	sem_prepare(&sem, 4U, 5U);
	k_object_find_fake.return_val = &kernel_unit_kobject;

	zassert_equal(z_vrfy_k_sem_count_get(&sem), 4U);

	assert_object_check(&sem, _OBJ_INIT_TRUE);
}

/**
 * @brief If the object check fails, z_vrfy_k_sem_count_get() raises an oops.
 *
 * @details
 * - Setup: count 4, limit 5. The object check fails.
 * - Action: z_vrfy_k_sem_count_get().
 * - Expected: one oops.
 *
 * @ingroup kernel_unit_sem_k_sem_count_get
 * @see z_vrfy_k_sem_count_get()
 */
ZTEST(sem_unit, test_syscall_count_get_oops_on_bad_object)
{
	struct k_sem sem;

	sem_prepare(&sem, 4U, 5U);
	fail_object_check(&sem);

	(void)z_vrfy_k_sem_count_get(&sem);

	zassert_equal(unit_syscall_oops_fake.call_count, 1);
}
#endif /* CONFIG_USERSPACE */

#ifdef CONFIG_OBJ_CORE_SEM
/*
 * Tests: Object core. Each test is in the group of the function that it
 * tests. The design text is in that group, or in the introduction of
 * the group kernel_unit_sem, at the top of this file.
 */

K_SEM_DEFINE(unit_static_sem, 1, 2);

/* Count the entries of obj_type_sem in the section k_obj_type. */
static int sem_obj_type_count(void)
{
	int count = 0;

	STRUCT_SECTION_FOREACH(k_obj_type, type) {
		if (type == &obj_type_sem) {
			count++;
		}
	}

	return count;
}

/**
 * @brief With CONFIG_OBJ_CORE_SEM, k_sem_init() links the object core of the semaphore to the
 * semaphore object type.
 *
 * @details
 * - Action: z_impl_k_sem_init() with count 0 and limit 1.
 * - Expected: one call of k_obj_core_init_and_link() with the object core
 *   of the semaphore and @c obj_type_sem.
 *
 * @ingroup kernel_unit_sem_k_sem_init
 * @see z_impl_k_sem_init()
 */
ZTEST(sem_unit, test_obj_core_init_links_semaphore)
{
	struct k_sem sem;

	zassert_equal(z_impl_k_sem_init(&sem, 0U, 1U), 0);

	zassert_equal(k_obj_core_init_and_link_fake.call_count, 1);
	zassert_equal_ptr(k_obj_core_init_and_link_fake.arg0_val, K_OBJ_CORE(&sem));
	zassert_equal_ptr(k_obj_core_init_and_link_fake.arg1_val, &obj_type_sem);
}

/**
 * @brief With CONFIG_OBJ_CORE_SEM, sem.c defines the object type @c obj_type_sem at build time,
 * with the ID K_OBJ_TYPE_SEM_ID.
 *
 * @details
 * K_OBJ_TYPE_DEFINE() defines the type itself, with its values. No code of
 * the test or of sem.c initializes the type before this test.
 * - Action: search the section @c k_obj_type for @c obj_type_sem, and read
 *   the type.
 * - Expected: one entry in the section. Its type ID is K_OBJ_TYPE_SEM_ID.
 *   Its object core offset is the offset of @c obj_core in @c struct
 *   @c k_sem. It has one range of permanent objects: the section @c k_sem,
 *   with the stride @c sizeof(struct k_sem), no pointers in the range. The
 *   second range is the end of the list (stride 0). The type has no
 *   registration refused (@c dropped and @c skipped are 0).
 *
 * @ingroup kernel_unit_sem_static
 */
ZTEST(sem_unit, test_obj_core_type_initialized_at_build_time)
{
	zassert_equal(sem_obj_type_count(), 1);
	zassert_equal(obj_type_sem.id, K_OBJ_TYPE_SEM_ID);
	zassert_equal(obj_type_sem.obj_core_offset, offsetof(struct k_sem, obj_core));
	zassert_equal_ptr(obj_type_sem.statics[0].start, STRUCT_SECTION_START(k_sem));
	zassert_equal_ptr(obj_type_sem.statics[0].end, STRUCT_SECTION_END(k_sem));
	zassert_equal(obj_type_sem.statics[0].stride, sizeof(struct k_sem));
	zassert_false(obj_type_sem.statics[0].indirect);
	zassert_equal(obj_type_sem.statics[1].stride, 0U);
	zassert_equal(obj_type_sem.dropped, 0U);
	zassert_equal(obj_type_sem.skipped, 0U);
}

/**
 * @brief The permanent object range of @c obj_type_sem contains the semaphores that K_SEM_DEFINE()
 * defines.
 *
 * @details
 * K_SEM_DEFINE() does not call k_sem_init(). Thus the object core code
 * finds these semaphores only through the range of the type.
 * - Setup: K_SEM_DEFINE() of one semaphore in the test.
 * - Action: compare the address of the semaphore with the first range of
 *   the type.
 * - Expected: the semaphore is in the range, at a multiple of the stride
 *   from the start.
 *
 * @ingroup kernel_unit_sem_static
 */
ZTEST(sem_unit, test_obj_core_type_covers_static_semaphores)
{
	const struct k_obj_range *range = &obj_type_sem.statics[0];
	uintptr_t start = (uintptr_t)range->start;
	uintptr_t end = (uintptr_t)range->end;
	uintptr_t obj = (uintptr_t)&unit_static_sem;

	zassert_true((obj >= start) && (obj < end));
	zassert_equal((obj - start) % range->stride, 0U);
}
#endif /* CONFIG_OBJ_CORE_SEM */

#endif /* !CONFIG_KERNEL_UNIT_SEM_REAL_SCHED */

/*
 * Tests: Semaphore on the reference scheduler. Each test is in the group of the function that it
 * tests. The design text is in that group, or in the introduction of
 * the group kernel_unit_sem, at the top of this file.
 */

/* The threads of the tests on the reference scheduler. */
static struct k_thread ref_main;
static struct k_thread ref_other;
static struct k_thread ref_a;
static struct k_thread ref_b;
static struct k_thread ref_c;

/* The semaphore that an action of the environment uses. */
static struct k_sem *env_sem;

#ifdef CONFIG_KERNEL_UNIT_SEM_REAL_SCHED

/*
 * The helpers on the real kernel/sched.c. The threads are real threads of the
 * adapter. The CPU runs ref_main after ref_install().
 */

#define woken   spied_woken
#define n_woken n_spied_woken

/* Install the real scheduler: ref_main runs with priority prio. */
static void ref_install(int prio)
{
	kernel_unit_contract_setup();
	kernel_unit_contract_thread(&ref_main, prio);
	kernel_unit_contract_start(&ref_main);
	n_woken = 0U;
	n_reschedules = 0U;
}

/* Add a ready thread. */
static void ref_thread(struct k_thread *thread, int prio)
{
	kernel_unit_contract_thread(thread, prio);
}

/* Let a thread wait on the semaphore (a wait in the past). */
static void ref_wait(struct k_thread *thread, struct k_sem *sem, k_timeout_t timeout)
{
	kernel_unit_contract_wait(thread, &sem->wait_q, timeout);
}

static void ref_env_thread(struct k_thread *thread, void (*action)(void))
{
	kernel_unit_contract_env_thread(thread, action);
}

static void ref_env_isr(void (*action)(void))
{
	kernel_unit_contract_env_isr(action);
}

/* The return value of the last wake of a thread. */
static int ref_ret(struct k_thread *thread)
{
	return kernel_unit_contract_ret(thread);
}

static bool ref_is_pending(struct k_thread *thread)
{
	return z_is_thread_pending(thread);
}

static bool ref_is_ready(struct k_thread *thread)
{
	return z_is_thread_ready(thread);
}

/* A thread has an armed timeout. */
static bool ref_is_armed(struct k_thread *thread)
{
	return z_is_thread_timeout_active(thread);
}

/* The number of calls of z_reschedule() by the unit since ref_install(). */
static unsigned int ref_reschedules(void)
{
	return n_reschedules;
}

static void ref_assert_ok(void)
{
	kernel_unit_contract_assert_ok();
}

#else /* CONFIG_KERNEL_UNIT_SEM_REAL_SCHED */

/*
 * The helpers on the reference fake of the scheduler (kernel_unit_sched_ref.h).
 */

/* The threads that the wakes of z_sched_wake() selected, in order (trace hook). */
static struct k_thread *woken[4];
static size_t n_woken;

static void record_wake(const struct kernel_unit_sched_ref_record *rec)
{
#ifdef CONFIG_KERNEL_UNIT_TRACE
	kernel_unit_trace_sched_ref(rec);
#endif
	if ((strcmp(rec->op, "WakeFirst") == 0) && (rec->thread != NULL) &&
	    (n_woken < ARRAY_SIZE(woken))) {
		woken[n_woken++] = rec->thread;
	}
}

/* Install the reference scheduler: ref_main runs with priority prio. */
static void ref_install(int prio)
{
	kernel_unit_sched_ref_install();
	kernel_unit_sched_ref_thread(&ref_main, prio);
	kernel_unit_sched_ref_set_current(&ref_main);
	n_woken = 0U;
	kernel_unit_sched_ref.trace = record_wake;
}

/* The fake state of a thread. */
static struct kernel_unit_sched_ref_thread *ref_of(struct k_thread *thread)
{
	return kernel_unit_sched_ref_of(thread);
}

/* Add a ready thread. */
static void ref_thread(struct k_thread *thread, int prio)
{
	kernel_unit_sched_ref_thread(thread, prio);
}

/* Let a thread wait on the semaphore (a wait in the past). */
static void ref_wait(struct k_thread *thread, struct k_sem *sem, k_timeout_t timeout)
{
	kernel_unit_sched_ref_wait(thread, &sem->wait_q, timeout);
}

static void ref_env_thread(struct k_thread *thread, void (*action)(void))
{
	kernel_unit_sched_ref_env_thread(thread, action);
}

static void ref_env_isr(void (*action)(void))
{
	kernel_unit_sched_ref_env_isr(action);
}

/* The return value of the last wake of a thread. */
static int ref_ret(struct k_thread *thread)
{
	return ref_of(thread)->ret;
}

static bool ref_is_pending(struct k_thread *thread)
{
	return ref_of(thread)->state == KERNEL_UNIT_SCHED_REF_PENDING;
}

static bool ref_is_ready(struct k_thread *thread)
{
	return ref_of(thread)->state == KERNEL_UNIT_SCHED_REF_READY;
}

/* A thread has an armed timeout. */
static bool ref_is_armed(struct k_thread *thread)
{
	return ref_of(thread)->armed;
}

/* The number of calls of z_reschedule() by the unit since ref_install(). */
static unsigned int ref_reschedules(void)
{
	return (unsigned int)z_reschedule_fake.call_count;
}

static void ref_assert_ok(void)
{
	kernel_unit_sched_ref_assert_ok();
}

#endif /* CONFIG_KERNEL_UNIT_SEM_REAL_SCHED */

/* Add a thread that waits on the semaphore with K_FOREVER. */
static void ref_waiter(struct k_thread *thread, int prio, struct k_sem *sem)
{
	ref_thread(thread, prio);
	ref_wait(thread, sem, K_FOREVER);
}

/* Actions of the environment */
static void env_gives(void)
{
	z_impl_k_sem_give(env_sem);
}

static void env_resets(void)
{
	z_impl_k_sem_reset(env_sem);
}

/**
 * @brief k_sem_give() hands the semaphore to the waiting thread with the highest priority.
 *
 * @details
 * - Setup: count 0, limit 1. ref_main runs with priority 5. ref_a (priority
 *   7) waits, then ref_b (priority 3) waits.
 * - Action: z_impl_k_sem_give().
 * - Expected: the give wakes ref_b, although ref_a waited first. ref_b gets 0
 *   (its k_sem_take() returns 0) and runs, because its priority is higher than
 *   the priority of ref_main. ref_a still waits. The count stays 0.
 *
 * @ingroup kernel_unit_sem_k_sem_give
 * @see z_impl_k_sem_give()
 */
ZTEST(sem_unit, test_ref_give_wakes_highest_priority_waiter)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 1U);
	ref_install(5);
	ref_waiter(&ref_a, 7, &sem);
	ref_waiter(&ref_b, 3, &sem);

	z_impl_k_sem_give(&sem);

	zassert_equal(n_woken, 1U);
	zassert_equal_ptr(woken[0], &ref_b);
	zassert_equal(ref_ret(&ref_b), 0);
	zassert_equal_ptr(_current, &ref_b);
	zassert_true(ref_is_pending(&ref_a));
	zassert_equal(sem.count, 0U);
	ref_assert_ok();
}

/**
 * @brief k_sem_give() hands the semaphore to waiting threads with the same priority in the order of
 * their wait.
 *
 * @details
 * - Setup: count 0, limit 1. ref_main runs with priority 1. ref_a, then ref_b
 *   wait, both with priority 5.
 * - Action: z_impl_k_sem_give() two times.
 * - Expected: the first give wakes ref_a, the second give wakes ref_b. Each
 *   one gets 0. ref_main keeps the CPU (its priority is higher). The count
 *   stays 0.
 *
 * @ingroup kernel_unit_sem_k_sem_give
 * @see z_impl_k_sem_give()
 */
ZTEST(sem_unit, test_ref_give_wakes_equal_priority_in_wait_order)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 1U);
	ref_install(1);
	ref_waiter(&ref_a, 5, &sem);
	ref_waiter(&ref_b, 5, &sem);

	z_impl_k_sem_give(&sem);
	z_impl_k_sem_give(&sem);

	zassert_equal(n_woken, 2U);
	zassert_equal_ptr(woken[0], &ref_a);
	zassert_equal_ptr(woken[1], &ref_b);
	zassert_equal(ref_ret(&ref_a), 0);
	zassert_equal(ref_ret(&ref_b), 0);
	zassert_equal_ptr(_current, &ref_main);
	zassert_equal(sem.count, 0U);
	ref_assert_ok();
}

/**
 * @brief A k_sem_take() that waits gets the semaphore from a k_sem_give() of another thread.
 *
 * @details
 * - Setup: count 0, limit 1. ref_main runs with priority 5. ref_other
 *   (priority 7) is ready. While ref_main waits, ref_other runs and calls
 *   z_impl_k_sem_give().
 * - Action: z_impl_k_sem_take() with K_FOREVER.
 * - Expected: the give wakes ref_main with 0, and the reschedule of the give
 *   switches back to ref_main. k_sem_take() returns 0. The count stays 0, and
 *   no thread waits.
 *
 * @ingroup kernel_unit_sem_k_sem_take
 * @see z_impl_k_sem_take()
 * @see z_impl_k_sem_give()
 */
ZTEST(sem_unit, test_ref_take_waits_for_give_of_other_thread)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 1U);
	ref_install(5);
	ref_thread(&ref_other, 7);
	env_sem = &sem;
	ref_env_thread(&ref_other, env_gives);

	zassert_equal(z_impl_k_sem_take(&sem, K_FOREVER), 0);

	zassert_equal_ptr(_current, &ref_main);
	zassert_equal(sem.count, 0U);
	zassert_is_null(z_waitq_head(&sem.wait_q));
	ref_assert_ok();
}

/**
 * @brief A k_sem_take() that waits gets the semaphore from a k_sem_give() of an ISR.
 *
 * @details
 * - Setup: count 0, limit 1. ref_main runs alone with priority 5. While
 *   ref_main waits, an ISR calls z_impl_k_sem_give().
 * - Action: z_impl_k_sem_take() with K_FOREVER.
 * - Expected: in the ISR, the give wakes ref_main, and z_reschedule() does
 *   not switch. At the exit of the ISR, the CPU selects ref_main.
 *   k_sem_take() returns 0, and the count stays 0.
 *
 * @ingroup kernel_unit_sem_k_sem_take
 * @see z_impl_k_sem_take()
 * @see z_impl_k_sem_give()
 */
ZTEST(sem_unit, test_ref_take_waits_for_give_of_isr)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 1U);
	ref_install(5);
	env_sem = &sem;
	ref_env_isr(env_gives);

	zassert_equal(z_impl_k_sem_take(&sem, K_FOREVER), 0);

	zassert_equal_ptr(_current, &ref_main);
	zassert_equal(sem.count, 0U);
	ref_assert_ok();
}

/**
 * @brief If no thread gives the semaphore, a k_sem_take() with a timeout returns -EAGAIN at the
 * timeout.
 *
 * @details
 * - Setup: count 0, limit 1. ref_main runs alone. No action of another
 *   thread.
 * - Action: z_impl_k_sem_take() with a timeout of 10 ticks.
 * - Expected: the timeout expires, and k_sem_take() returns -EAGAIN. ref_main
 *   is not in the wait queue and has no armed timeout. The count stays 0.
 *
 * @ingroup kernel_unit_sem_k_sem_take
 * @see z_impl_k_sem_take()
 */
ZTEST(sem_unit, test_ref_take_timeout_returns_eagain)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 1U);
	ref_install(5);

	zassert_equal(z_impl_k_sem_take(&sem, TEST_TIMEOUT), -EAGAIN);

	zassert_is_null(z_waitq_head(&sem.wait_q));
	zassert_false(ref_is_armed(&ref_main));
	zassert_equal(sem.count, 0U);
	ref_assert_ok();
}

/**
 * @brief The give ends a timed wait: the woken thread keeps no timeout.
 *
 * @details
 * - Setup: count 0, limit 1. ref_main runs with priority 3. ref_a (priority
 *   7) waits with a timeout of 10 ticks.
 * - Action: z_impl_k_sem_give().
 * - Expected: ref_a is ready with 0 and has no armed timeout. Thus a late
 *   timeout cannot end a later wait of ref_a. ref_main keeps the CPU, because
 *   ref_a has a lower priority.
 *
 * @ingroup kernel_unit_sem_k_sem_give
 * @see z_impl_k_sem_give()
 */
ZTEST(sem_unit, test_ref_give_ends_timed_wait)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 1U);
	ref_install(3);
	ref_thread(&ref_a, 7);
	ref_wait(&ref_a, &sem, TEST_TIMEOUT);

	z_impl_k_sem_give(&sem);

	zassert_true(ref_is_ready(&ref_a));
	zassert_equal(ref_ret(&ref_a), 0);
	zassert_false(ref_is_armed(&ref_a));
	zassert_equal_ptr(_current, &ref_main);
	ref_assert_ok();
}

/**
 * @brief k_sem_reset() wakes all waiting threads with -EAGAIN, in wait queue order, and
 * reschedules once.
 *
 * @details
 * - Setup: count 0, limit 1. ref_main runs with priority 5. ref_a (7), ref_b
 *   (3) and ref_c (7) wait in this order.
 * - Action: z_impl_k_sem_reset().
 * - Expected: the wakes take ref_b, ref_a, ref_c. Each one gets -EAGAIN. No
 *   thread waits. After the one reschedule, ref_b runs (the highest
 *   priority). The count is 0.
 *
 * @ingroup kernel_unit_sem_k_sem_reset
 * @see z_impl_k_sem_reset()
 */
ZTEST(sem_unit, test_ref_reset_wakes_all_waiters_with_eagain)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 1U);
	ref_install(5);
	ref_waiter(&ref_a, 7, &sem);
	ref_waiter(&ref_b, 3, &sem);
	ref_waiter(&ref_c, 7, &sem);

	z_impl_k_sem_reset(&sem);

	zassert_equal(n_woken, 3U);
	zassert_equal_ptr(woken[0], &ref_b);
	zassert_equal_ptr(woken[1], &ref_a);
	zassert_equal_ptr(woken[2], &ref_c);
	zassert_equal(ref_ret(&ref_a), -EAGAIN);
	zassert_equal(ref_ret(&ref_b), -EAGAIN);
	zassert_equal(ref_ret(&ref_c), -EAGAIN);
	zassert_is_null(z_waitq_head(&sem.wait_q));
	zassert_equal(ref_reschedules(), 1U);
	zassert_equal_ptr(_current, &ref_b);
	zassert_equal(sem.count, 0U);
	ref_assert_ok();
}

/**
 * @brief A k_sem_take() that waits returns -EAGAIN when another thread resets the semaphore.
 *
 * @details
 * - Setup: count 0, limit 1. ref_main runs with priority 5. ref_other
 *   (priority 7) is ready. While ref_main waits, ref_other calls
 *   z_impl_k_sem_reset().
 * - Action: z_impl_k_sem_take() with K_FOREVER.
 * - Expected: k_sem_take() returns -EAGAIN, the value of the reset. The
 *   count is 0. Without the reset, this wait never ends (K_FOREVER).
 *
 * @ingroup kernel_unit_sem_k_sem_take
 * @see z_impl_k_sem_take()
 * @see z_impl_k_sem_reset()
 */
ZTEST(sem_unit, test_ref_take_wait_ended_by_reset)
{
	struct k_sem sem;

	sem_prepare(&sem, 0U, 1U);
	ref_install(5);
	ref_thread(&ref_other, 7);
	env_sem = &sem;
	ref_env_thread(&ref_other, env_resets);

	zassert_equal(z_impl_k_sem_take(&sem, K_FOREVER), -EAGAIN);

	zassert_equal_ptr(_current, &ref_main);
	zassert_equal(sem.count, 0U);
	ref_assert_ok();
}

#ifdef CONFIG_KERNEL_UNIT_SEM_GEN
/*
 * Tests that scripts/tla/gen_ksem_tests.py made from the behaviors of the model KSem. They use
 * the helpers above, on the reference fake and on the real scheduler.
 */
#include "test_sem_gen.inc"
#endif /* CONFIG_KERNEL_UNIT_SEM_GEN */
