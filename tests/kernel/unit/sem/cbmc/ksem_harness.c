/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * CBMC harness: z_impl_k_sem_give() against KSem!Give and z_impl_k_sem_take()
 * against KSem!Take, for all inputs. PREDICATE UNDER REVIEW: see
 * common/include/ksem_step_pred.h and README.rst.
 *
 * Build: the scenarios kernel.unit.sem.cbmc.*. The harness includes sem.c
 * (or a mutant, SEM_C) with the compile flags and the shadow headers of the
 * unit test (tests/kernel/unit/sem). The callees of sem.c are stubs with
 * nondeterministic results within the scheduler contract
 * (spec/tla/kernel/Scheduler.tla). The FFF fakes are not linked.
 *
 * spinlock.h stays real, as in the unit test. k_spin_lock() and
 * k_spin_unlock() call the stubs unit_arch_irq_lock() and
 * unit_arch_irq_unlock().
 *
 * Atomicity check. The model makes one call one step. The harness checks
 * the lock discipline that this needs, for one thread:
 *
 * - The stub of the lock gives the semaphore and the wait queue new
 *   nondeterministic values (other actors ran before the lock). Thus a
 *   read before the lock gives a wrong result, and the predicate fails.
 * - A write before the lock or after the release is a separate property.
 * - The lock is taken once, first. It is released once, last, with its key.
 *
 * Options (-D):
 * - KSEM_RUNTIME_CHECKS=1: the start state satisfies the init checks of
 *   z_impl_k_sem_init(): limit > 0 and count <= limit (model constant
 *   RuntimeChecks = TRUE, invariant CountLeLimit). 0: any count and limit.
 */

#include <zephyr/ztest.h>

/*
 * k_spin_lock() and k_spin_unlock() ignore the lock without
 * CONFIG_SPIN_VALIDATE. The wrappers record which lock sem.c uses. They are
 * defined after sem.c, which owns sem_lock.
 */
static k_spinlock_key_t harness_spin_lock(struct k_spinlock *l);
static void harness_spin_unlock(struct k_spinlock *l, k_spinlock_key_t key);
#define k_spin_lock(l) harness_spin_lock(l)
#define k_spin_unlock(l, k) harness_spin_unlock((l), (k))

#ifndef SEM_C
#define SEM_C <kernel/sem.c>
#endif
#include SEM_C

#define KSEM_CHECK(cond, msg) (__CPROVER_assert((cond), msg), (cond))
#include <ksem_step_pred.h>

#ifndef KSEM_RUNTIME_CHECKS
#define KSEM_RUNTIME_CHECKS 1
#endif

#ifdef CONFIG_POLL
_Static_assert(K_POLL_STATE_SEM_AVAILABLE == KSEM_POLL_SEM_AVAILABLE,
	       "PollSemAvailable of the model");
#define POLL_CFG true
#else
#define POLL_CFG false
#endif
_Static_assert(-EBUSY == KSEM_EBUSY, "EBUSY of the model");

unsigned int nondet_uint(void);
int nondet_int(void);
k_ticks_t nondet_ticks(void);
bool nondet_bool(void);

/* Phase of the call, for the order of the calls */
enum phase {
	PH_BEFORE,
	PH_LOCKED,
	PH_RELEASED,
};

static struct k_sem *g_sem;
static struct k_sem g_entry;       /* the semaphore at the entry of the call */
static struct ksem_abs g_q;        /* only waitq_len and waitq are used: the wait queue */
static struct ksem_abs g_pre;      /* abstract state when the lock is taken */
static struct ksem_abs g_rel;      /* abstract state at the release */
static struct ksem_obs g_obs;
static enum phase g_phase;

/* Layer A contract: order of the calls (the arguments are in the call log, g_obs) */
static unsigned int g_locks;
static unsigned int g_releases;
static unsigned int g_key;
static bool g_write_before_lock;
static bool g_call_outside_cs;
static bool g_spin_arg_ok = true;  /* the lock argument of the wrapper in use */
static k_ticks_t g_call_ticks;     /* the timeout of the take */

static struct ksem_abs abs_of(const struct k_sem *sem)
{
	struct ksem_abs a = g_q;

	a.count = sem->count;
	a.limit = sem->limit;
	return a;
}

/* Byte compare (no memcmp: its newlib prototype has no CBMC body for ILP32) */
static bool same_bytes(const void *a, const void *b, size_t n)
{
	const unsigned char *pa = a;
	const unsigned char *pb = b;

	for (size_t k = 0; k < n; k++) {
		if (pa[k] != pb[k]) {
			return false;
		}
	}
	return true;
}

static void note_call(void)
{
	if (g_phase != PH_LOCKED) {
		g_call_outside_cs = true;
	}
}

/* Append a call to the log of g_obs: Waitable!Call(fn, o, arg, ret, res, t). */
static void log_call(enum ksem_fn fn, int arg, int ret, unsigned int res, int thread,
		     bool args_ok)
{
	if (g_obs.n_calls < KSEM_MAXLOG) {
		struct ksem_call *c = &g_obs.calls[g_obs.n_calls];

		c->fn = fn;
		c->arg = arg;
		c->ret = ret;
		c->res = res;
		c->thread = thread;
		c->args_ok = args_ok;
	}
	g_obs.n_calls++;
}

static enum ksem_fn last_fn(void)
{
	return g_obs.calls[g_obs.n_calls - 1U].fn;
}

/* --- Wrappers of k_spin_lock() and k_spin_unlock() --- */

/* The arch stub below does not see the lock. The wrapper passes the fact on. */
static k_spinlock_key_t harness_spin_lock(struct k_spinlock *l)
{
	g_spin_arg_ok = (l == &sem_lock);
	return (k_spin_lock)(l);
}

static void harness_spin_unlock(struct k_spinlock *l, k_spinlock_key_t key)
{
	g_spin_arg_ok = (l == &sem_lock);
	(k_spin_unlock)(l, key);
}

/* --- Stubs of the arch layer (unit_arch_irq_lock(), unit_arch_irq_unlock()) --- */

/* The assertion of k_sem_take() (only with CONFIG_ASSERT): any context. */
bool arch_is_in_isr(void)
{
	return nondet_bool();
}

unsigned int unit_arch_irq_lock(void)
{
	if (g_phase != PH_BEFORE) {
		g_call_outside_cs = true;
	}
	g_locks++;
	if (g_sem->count != g_entry.count || g_sem->limit != g_entry.limit) {
		g_write_before_lock = true;
	}

	/* Other actors ran before the lock: any state of the model */
	g_sem->count = nondet_uint();
	g_sem->limit = nondet_uint();
#if KSEM_RUNTIME_CHECKS
	__CPROVER_assume(g_sem->limit > 0U && g_sem->count <= g_sem->limit);
#endif
	g_q.waitq_len = nondet_uint();
	__CPROVER_assume(g_q.waitq_len <= KSEM_MAXQ);
	for (int k = 0; k < KSEM_MAXQ; k++) {
		g_q.waitq[k] = nondet_int();
		__CPROVER_assume(g_q.waitq[k] != KSEM_IDLE);
	}
	/* No assumption of NoWaitWhileAvailable: Give does not need it. */

	g_pre = abs_of(g_sem);
	g_phase = PH_LOCKED;
	g_key = nondet_uint();
	log_call(KSEM_FN_LOCK, 0, 0, g_pre.count, KSEM_IDLE, g_spin_arg_ok);
	g_spin_arg_ok = true;
	return g_key;
}

/* The release of sem_lock: k_spin_unlock(), z_reschedule() or z_pend_curr(). */
static void release(enum ksem_fn fn, int arg, int ret, bool args_ok)
{
	note_call();
	g_releases++;
	g_rel = abs_of(g_sem);
	g_phase = PH_RELEASED;
	log_call(fn, arg, ret, g_rel.count, KSEM_IDLE, args_ok);
}

void unit_arch_irq_unlock(unsigned int key)
{
	bool ok = g_spin_arg_ok && key == g_key;

	g_spin_arg_ok = true;
	release(KSEM_FN_UNLOCK, 0, 0, ok);
}

/* --- Stubs of the scheduler (layer A) --- */

void z_reschedule(struct k_spinlock *lock, k_spinlock_key_t key)
{
	release(KSEM_FN_RESCHED, 0, 0, lock == &sem_lock && (unsigned int)key.key == g_key);
}

/* WakeFirst(o, ret, data): the first waiter leaves the queue. FALSE if empty. */
bool z_sched_wake(_wait_q_t *wait_q, int swap_retval, void *swap_data)
{
	bool woke = false;
	int thread = KSEM_IDLE;

	note_call();
	if (g_q.waitq_len > 0U) {
		thread = g_q.waitq[0];
		for (int k = 0; k + 1 < KSEM_MAXQ; k++) {
			g_q.waitq[k] = g_q.waitq[k + 1];
		}
		g_q.waitq_len--;
		woke = true;
	}
	log_call(KSEM_FN_WAKE, swap_retval, woke, g_sem->count, thread,
		 wait_q == &g_sem->wait_q && swap_data == NULL);
	return woke;
}

/* Poll events: a polling thread can become ready (free result). */
bool z_handle_obj_poll_events(sys_dlist_t *events, uint32_t state)
{
	bool ready = nondet_bool();

	note_call();
#ifdef CONFIG_POLL
	log_call(KSEM_FN_POLL, (int)state, ready, g_sem->count, KSEM_IDLE,
		 events == &g_sem->poll_events);
#else
	log_call(KSEM_FN_POLL, (int)state, ready, g_sem->count, KSEM_IDLE, false);
#endif
	return ready;
}

/*
 * PendCurr(a, o, to): the release of a take that waits. The return value is
 * free; it is the ret of the entry in the log.
 */
int z_pend_curr(struct k_spinlock *lock, k_spinlock_key_t key, _wait_q_t *wait_q,
		k_timeout_t timeout)
{
	int ret = nondet_int();
	enum ksem_timeout to = K_TIMEOUT_EQ(timeout, K_FOREVER) ? KSEM_TO_FOREVER
			       : K_TIMEOUT_EQ(timeout, K_NO_WAIT) ? KSEM_TO_NO_WAIT
								  : KSEM_TO_TICKS;

	release(KSEM_FN_PEND, ksem_timeout_arg(to), ret,
		lock == &sem_lock && wait_q == &g_sem->wait_q &&
		(unsigned int)key.key == g_key && timeout.ticks == g_call_ticks);
	return ret;
}

/* --- The harnesses --- */

/* The lock discipline of one call (layer A, atomicity of the step). */
static void check_lock_discipline(const struct k_sem *sem)
{
	struct ksem_abs post = abs_of(sem);

	__CPROVER_assert(g_locks == 1U, "CS: sem_lock is locked exactly once");
	__CPROVER_assert(g_releases == 1U, "CS: sem_lock is released exactly once");
	__CPROVER_assert(!g_call_outside_cs, "CS: each callee is called under sem_lock");
	__CPROVER_assert(!g_write_before_lock, "CS: no write to count/limit before the lock");
	__CPROVER_assert(post.count == g_rel.count && post.limit == g_rel.limit,
			 "CS: no write to count/limit after the release");
	__CPROVER_assert(same_bytes(&sem->wait_q, &g_entry.wait_q, sizeof(sem->wait_q)),
			 "Frame: sem->wait_q unchanged (the scheduler owns it)");
#ifdef CONFIG_POLL
	__CPROVER_assert(same_bytes(&sem->poll_events, &g_entry.poll_events,
				    sizeof(sem->poll_events)),
			 "Frame: sem->poll_events unchanged");
#endif
}

void harness_give(void)
{
	struct k_sem sem; /* nondeterministic contents */

	g_sem = &sem;
	g_entry = sem;
	g_phase = PH_BEFORE;

	z_impl_k_sem_give(&sem);

	check_lock_discipline(&sem);

	/* The step of the model: pre at the lock, post at the release */
	(void)ksem_give_step(&g_pre, &g_rel, &g_obs, POLL_CFG);

#ifdef KSEM_REACH
	/*
	 * Vacuity probes: each one must FAIL. A failure shows that CBMC found
	 * an execution of this case, so the properties above are not true only
	 * because the case is unreachable.
	 */
	__CPROVER_assert(!(g_pre.waitq_len == KSEM_MAXQ), "Reach: wake with a full queue");
	__CPROVER_assert(!(g_pre.waitq_len == 0U && g_pre.count < g_pre.limit &&
			   last_fn() == KSEM_FN_UNLOCK),
			 "Reach: increment, unlock");
	__CPROVER_assert(!(g_pre.waitq_len == 0U && g_pre.count < g_pre.limit &&
			   last_fn() == KSEM_FN_RESCHED),
			 "Reach: increment, resched (poll ready)");
	__CPROVER_assert(!(g_pre.waitq_len == 0U && g_pre.count == g_pre.limit &&
			   g_pre.count == KSEM_UMAX),
			 "Reach: no waiter, count = limit = UMax");
	__CPROVER_assert(!(g_pre.waitq_len == 0U && g_pre.count == g_pre.limit &&
			   g_pre.count < KSEM_UMAX),
			 "Reach: no waiter, count = limit < UMax");
	__CPROVER_assert(!(g_pre.waitq_len == 0U && g_pre.count == KSEM_UMAX &&
			   g_pre.limit != KSEM_UMAX),
			 "Reach: no waiter, count = UMax # limit (wrap)");
	__CPROVER_assert(!(g_pre.waitq_len == 0U && g_pre.count > g_pre.limit),
			 "Reach: no waiter, count > limit");
	__CPROVER_assert(!(g_pre.waitq_len == 0U && g_pre.limit == 0U), "Reach: limit 0");
	__CPROVER_assert(!(g_pre.waitq_len > 0U && g_pre.count > 0U),
			 "Reach: waiter and count > 0");
#endif
}

void harness_take(void)
{
	struct k_sem sem; /* nondeterministic contents */
	k_timeout_t timeout;
	enum ksem_timeout to;
	int ret;

	timeout.ticks = nondet_ticks();
	to = K_TIMEOUT_EQ(timeout, K_FOREVER) ? KSEM_TO_FOREVER
	     : K_TIMEOUT_EQ(timeout, K_NO_WAIT) ? KSEM_TO_NO_WAIT
						: KSEM_TO_TICKS;
	g_sem = &sem;
	g_entry = sem;
	g_phase = PH_BEFORE;
	g_call_ticks = timeout.ticks;

	ret = z_impl_k_sem_take(&sem, timeout);
	g_obs.ret = ret;

	check_lock_discipline(&sem);

	(void)ksem_take_step(&g_pre, &g_rel, &g_obs, to);

#ifdef KSEM_REACH
	__CPROVER_assert(!(g_pre.count > 0U), "Reach: take available");
	__CPROVER_assert(!(g_pre.count == 0U && to == KSEM_TO_NO_WAIT), "Reach: take busy");
	__CPROVER_assert(!(g_pre.count == 0U && to == KSEM_TO_FOREVER), "Reach: wait forever");
	__CPROVER_assert(!(g_pre.count == 0U && to == KSEM_TO_TICKS), "Reach: wait with ticks");
	__CPROVER_assert(!(g_pre.count == KSEM_UMAX), "Reach: take at UMax");
#endif
}
