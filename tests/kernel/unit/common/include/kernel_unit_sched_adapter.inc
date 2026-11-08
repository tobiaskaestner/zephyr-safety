/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * The adapter of the contract tests on the real kernel/sched.c (see
 * kernel_unit_sched_contract.h). The source file of an application includes
 * this file after kernel/sched.c, because the start of a test calls the
 * static update_cache() of sched.c. The applications sched and sem (scenario
 * kernel.unit.sem.real_sched) include it.
 *
 * The including file needs these headers before kernel/sched.c: ztest,
 * kernel_unit.h, kernel_unit_platform.h, kernel_unit_sched_contract.h,
 * fakes/timeout.h, fakes/timeslicing.h, fakes/thread.h, fakes/fatal.h and,
 * with CONFIG_ASSERT, fakes/assert.h.
 */

/* Maximum number of threads of one test. */
#define MAX_THREADS 8

/* The threads of the test, for the invariants. */
static struct k_thread *threads[MAX_THREADS];
static size_t n_threads;

/* The checks that the test expects, and the checks that failed. */
static unsigned int expected;
static unsigned int found;

/* The actions of the environment steps, as arguments of the platform steps. */
static kernel_unit_contract_action_t boxes[KERNEL_UNIT_PLATFORM_MAX_STEPS + 4];
static size_t n_boxes;

static struct k_thread *idle_thread(void)
{
	return &z_idle_threads[0];
}

static void run_boxed(void *arg)
{
	kernel_unit_contract_action_t *action = arg;

	if (*action != NULL) {
		(*action)();
	}
}

static void *box(kernel_unit_contract_action_t action)
{
	if (n_boxes >= ARRAY_SIZE(boxes)) {
		ztest_test_fail();
		return NULL;
	}
	boxes[n_boxes] = action;

	return &boxes[n_boxes++];
}

int kernel_unit_contract_ret(struct k_thread *thread)
{
#ifdef CONFIG_USE_SWITCH
	return thread->swap_retval;
#else
	return thread->arch.swap_return_value;
#endif
}

/* The invariants of Scheduler on the real state, for the threads of the test. */
static unsigned int invariants(void)
{
	unsigned int bad = 0U;
	struct k_thread *cur = _current;
	bool pendsv = kernel_unit_platform.pendsv;

	if ((cur != idle_thread()) && !pendsv && !z_is_thread_ready(cur)) {
		bad |= KERNEL_UNIT_CONTRACT_CUR_IS_READY;
	}
	for (size_t i = 0; i < n_threads; i++) {
		struct k_thread *t = threads[i];
		bool pending = z_is_thread_pending(t);

		if ((pending != (t->base.pended_on != NULL)) ||
		    (pending && (kernel_unit_contract_ret(t) != -EAGAIN))) {
			bad |= KERNEL_UNIT_CONTRACT_PENDING_IS_QUEUED;
		}
		if (z_is_thread_timeout_active(t) && !pending) {
			bad |= KERNEL_UNIT_CONTRACT_ARMED_ARE_PENDING;
		}
		if (z_is_thread_dead(t) &&
		    ((t->base.pended_on != NULL) || ((t == cur) && !pendsv))) {
			bad |= KERNEL_UNIT_CONTRACT_DEAD_IS_INERT;
		}
		if (z_is_thread_ready(t) && !z_is_thread_queued(t)) {
			bad |= KERNEL_UNIT_CONTRACT_NO_LOST_THREAD;
		}
	}
	if (!kernel_unit_platform_locked() && !pendsv && (cur != _kernel.ready_q.cache)) {
		bad |= KERNEL_UNIT_CONTRACT_RUN_RULE_HOLDS;
	}

	return bad;
}

/* The checks of the platform model, as checks of the contract. */
static unsigned int platform_found(void)
{
	unsigned int f = kernel_unit_platform.found;
	unsigned int bad = 0U;

	if ((f & (KERNEL_UNIT_PLATFORM_MISUSE | KERNEL_UNIT_PLATFORM_SWITCH_LOCKED)) != 0U) {
		bad |= KERNEL_UNIT_CONTRACT_MISUSE;
	}
	if ((f & KERNEL_UNIT_PLATFORM_NO_RETURN) != 0U) {
		bad |= KERNEL_UNIT_CONTRACT_NO_RETURN;
	}

	return bad;
}

/* A check point: the end of an environment step or of an adapter action. */
static void check_point(void)
{
	unsigned int bad;

	if (kernel_unit_platform.halted) {
		return;
	}
	bad = invariants();
	found |= bad;
	if ((bad & ~expected) != 0U) {
		TC_PRINT("sched: invariants 0x%x false at a check point\n", bad & ~expected);
		ztest_test_fail();
	}
}

void kernel_unit_contract_setup(void)
{
	struct k_thread *idle = idle_thread();

	memset(idle, 0, sizeof(*idle));
	idle->base.prio = K_IDLE_PRIO;
	z_init_thread_timeout(&idle->base);
#ifdef CONFIG_USE_SWITCH
	idle->switch_handle = idle;
#endif
	_kernel.cpus[0].idle_thread = idle;
	_kernel.cpus[0].current = idle;
	_priq_run_init(&_kernel.ready_q.runq);
	_kernel.ready_q.cache = idle;
	kernel_unit_platform_install();
	kernel_unit_platform.check_point = check_point;
	n_threads = 0U;
	n_boxes = 0U;
	expected = 0U;
	found = 0U;
}

/* A new thread: the fields that z_init_thread_base() and arch_new_thread() set. */
void kernel_unit_contract_thread(struct k_thread *thread, int prio)
{
	memset(thread, 0, sizeof(*thread));
	thread->base.prio = (int8_t)prio;
	z_init_thread_timeout(&thread->base);
	z_waitq_init(&thread->join_queue);
#ifdef CONFIG_USE_SWITCH
	/* A thread that does not run has a switch handle (arch_new_thread()). */
	thread->switch_handle = thread;
#endif
	if (n_threads < ARRAY_SIZE(threads)) {
		threads[n_threads++] = thread;
	} else {
		ztest_test_fail();
	}
	z_ready_thread(thread);
}

void kernel_unit_contract_start(struct k_thread *thread)
{
	struct k_thread *cur = (thread != NULL) ? thread : idle_thread();

#ifdef CONFIG_USE_SWITCH
	_current->switch_handle = _current;
	cur->switch_handle = NULL;
#endif
	_kernel.cpus[0].current = cur;
	K_SPINLOCK(&_sched_spinlock) {
		update_cache(0);
	}
	/* The test sees only the calls of its action. */
	RESET_FAKE(z_time_slice_reset);
	FFF_RESET_HISTORY();
	kernel_unit_platform.n_switches = 0U;
	kernel_unit_platform.pendsv_requests = 0U;
}

/* The state after PendCurr of the thread and its switch (arch_swap() writes -EAGAIN). */
void kernel_unit_contract_wait(struct k_thread *thread, _wait_q_t *wait_q, k_timeout_t timeout)
{
	K_SPINLOCK(&_sched_spinlock) {
		z_sched_add_to_waitq_locked(thread, wait_q);
		(void)z_add_thread_timeout(thread, timeout);
	}
	thread->arch.swap_return_value = -EAGAIN;
#ifdef CONFIG_USE_SWITCH
	thread->swap_retval = -EAGAIN;
#endif
}

void kernel_unit_contract_env_thread(struct k_thread *thread, kernel_unit_contract_action_t action)
{
	kernel_unit_platform_env_thread(thread, run_boxed, box(action));
}

void kernel_unit_contract_env_isr(kernel_unit_contract_action_t action)
{
	kernel_unit_platform_env_isr(run_boxed, box(action));
}

void kernel_unit_contract_env_timeout(void)
{
	kernel_unit_platform_env_timeout();
}

/*
 * z_thread_abort() of kernel/thread.c (thread.c:1751-1766), without the
 * essential thread: the scheduler lock, then z_thread_halt(). An abort of the
 * current thread by itself does not return (z_swap_locked() of a dead thread).
 */
static void thread_abort(void *arg)
{
	struct k_thread *thread = arg;
	k_spinlock_key_t key = z_sched_spinlock_lock();

	if (z_is_thread_dead(thread)) {
		z_sched_spinlock_unlock(key);
		return;
	}
	if ((thread == _current) && !kernel_unit_platform.in_isr) {
		kernel_unit_contract_expect(KERNEL_UNIT_CONTRACT_NO_RETURN);
		z_thread_halt(thread, key, true);
#ifdef CONFIG_ASSERT
		/*
		 * The real switch does not return. The harness returns, and
		 * z_thread_halt() then asserts "aborted _current back from dead":
		 * an assertion of the harness, not of the code.
		 */
		if (assert_post_action_fake.call_count > 0U) {
			assert_post_action_fake.call_count--;
		}
#endif
		return;
	}
	z_thread_halt(thread, key, true);
}

void kernel_unit_contract_env_abort(struct k_thread *thread)
{
	kernel_unit_platform_env_running(thread_abort, thread);
}

void kernel_unit_contract_run_isr(kernel_unit_contract_action_t action)
{
	kernel_unit_platform_run_isr(run_boxed, box(action));
	check_point();
}

void kernel_unit_contract_timeout(void)
{
	if (!kernel_unit_platform_timer_isr()) {
		TC_PRINT("sched: a timeout without an armed timeout\n");
		ztest_test_fail();
	}
	check_point();
}

void kernel_unit_contract_abort(struct k_thread *thread)
{
	if (_current == idle_thread()) {
		kernel_unit_platform_run_isr(thread_abort, thread);
	} else {
		thread_abort(thread);
	}
	check_point();
}

/*
 * z_impl_k_thread_priority_set() of kernel/thread.c (thread.c:1628-1642),
 * without the check of the priority.
 */
void kernel_unit_contract_set_prio(struct k_thread *thread, int prio)
{
	bool need_sched = z_thread_prio_set(thread, prio);

	if (need_sched && (_current->base.sched_locked == 0U)) {
		z_reschedule_unlocked();
	}
	check_point();
}

int kernel_unit_contract_unpend_all(_wait_q_t *wait_q)
{
	return z_unpend_all(wait_q);
}

void kernel_unit_contract_expect_panic(void)
{
}

struct k_thread *kernel_unit_contract_current(void)
{
	return (_current == idle_thread()) ? NULL : _current;
}

struct k_thread *kernel_unit_contract_next(void)
{
	return (_kernel.ready_q.cache == idle_thread()) ? NULL : _kernel.ready_q.cache;
}

bool kernel_unit_contract_irq_locked(void)
{
	return kernel_unit_platform_locked();
}

size_t kernel_unit_contract_waiters(_wait_q_t *wait_q, struct k_thread **out, size_t max)
{
	struct k_thread *t;
	size_t count = 0U;

	_WAIT_Q_FOR_EACH(wait_q, t) {
		if (count < max) {
			out[count] = t;
		}
		count++;
	}

	return count;
}

void kernel_unit_contract_expect(unsigned int checks)
{
	expected |= checks;
	if ((checks & KERNEL_UNIT_CONTRACT_MISUSE) != 0U) {
		kernel_unit_platform_expect(KERNEL_UNIT_PLATFORM_MISUSE |
					    KERNEL_UNIT_PLATFORM_SWITCH_LOCKED);
	}
	if ((checks & KERNEL_UNIT_CONTRACT_NO_RETURN) != 0U) {
		kernel_unit_platform_expect(KERNEL_UNIT_PLATFORM_NO_RETURN);
	}
}

unsigned int kernel_unit_contract_found(void)
{
	unsigned int now = kernel_unit_platform.halted ? 0U : invariants();

	return found | now | platform_found();
}

void kernel_unit_contract_assert_ok(void)
{
	unsigned int unexpected;

	check_point();
	kernel_unit_platform_assert_ok();
	unexpected = (found | platform_found()) & ~expected;
	if (unexpected != 0U) {
		TC_PRINT("sched: unexpected failed checks 0x%x\n", unexpected);
		ztest_test_fail();
	}
}
