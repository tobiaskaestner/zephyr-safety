/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * PREDICATE UNDER REVIEW. The predicates are a hand translation of the
 * actions of spec/tla/kernel/KSem.tla. A person must review each conjunct
 * against the action before a result of the CBMC harness is evidence
 * (tests/kernel/unit/sem/cbmc/README.rst).
 *
 * KSem!Give and KSem!Take as C predicates over the abstract state before
 * the call (pre), the abstract state at the release of sem_lock (post) and
 * the observation of the call (obs). The header has no CBMC or ztest code.
 * The includer defines KSEM_CHECK():
 *
 * - CBMC harness (tests/kernel/unit/sem/cbmc/): one property for each
 *   conjunct (__CPROVER_assert).
 * - A unit test: a zassert, or a plain bool.
 *
 * Sources: kernel/KSem.tla, Give(o, a) = Waitable!Give with SemSettle,
 * and Take(o, a, to) = Waitable!Take with SemAvail, SemConsume and EBUSY,
 * with TakeReturn(t) for the value of a take that waited. First written for
 * the proof of concept of the workspace notes (tla/KSem.tla, the same
 * semantics of give and take).
 *
 * Mapping of the TLA+ variables:
 *
 * - count, limit: sem->count, sem->limit (r[o].count, r[o].limit).
 * - the wait queue of o (Scheduler!WQ!Ordered(o)): the wait queue of the
 *   scheduler stub (the C code of sem.c does not see it). Bounded to
 *   KSEM_MAXQ threads.
 * - obs.calls: obs.calls[k] of struct ksem_obs, one entry for each call of
 *   the step, as Waitable!Call(fn, o, arg, ret, res, t): fn, arg, ret, res
 *   and thread (t) are the fields of the model. Idle is KSEM_IDLE. The
 *   field obj (o) is args_ok: the pointer arguments of the call are the ones
 *   of the object (the lock sem_lock, the key of the lock, &sem->wait_q,
 *   &sem->poll_events, the timeout of the call). The predicate compares
 *   the log with the sequence of the branch, entry by entry.
 * - LockCall: arch_irq_lock() (below k_spin_lock()); ReleaseCall:
 *   arch_irq_unlock() ("unlock") or z_reschedule() ("resched"); WakeCall:
 *   z_sched_wake() (arg = the swap_retval argument, ret = woke, thread = the
 *   thread that it woke; swapRet'[t] = OK); PollCall:
 *   z_handle_obj_poll_events() (arg = the state, ret = ready, \E ready \in
 *   PollResults(Poll); without CONFIG_POLL, sem.c does not call it, and ready
 *   is FALSE); PendCall: z_pend_curr() (arg = TimeoutArg(to)). res is the
 *   count at the call.
 * - The ret of the PendCall is the return value of z_pend_curr(). The model
 *   has 0 there and gives the value later (TakeReturn).
 * - obs.ret: the return value of z_impl_k_sem_take(). For a take that
 *   waits, TakeReturn gives the swap return value of the wait unchanged:
 *   the return value of z_pend_curr().
 *
 * Not in the predicates:
 *
 * - ghost or thread state of the model, not in struct k_sem: r[o].init,
 *   CanCall(a), the thread state, the timeouts, tokens, req.
 * - panic = "none".
 * - The ISR guard of Take, (a \in Isrs /\ to # "NO_WAIT") => IsrWaits. In C
 *   it is an __ASSERT(), and no harness configuration has CONFIG_ASSERT.
 * - The effects of PendCurr: WQ!Add(a, o), the thread state, swapRet'[a] =
 *   EAGAIN and the timeout. They are the part of the scheduler (stub
 *   contract). sem.c only gives &sem->wait_q (args_ok of the PendCall).
 * - woken = Head(waitq) and waitq' = Tail(waitq) check the stub of
 *   z_sched_wake(). The selection of the thread (WQ!Best) is the contract of
 *   the scheduler. The contribution of sem.c is the call with
 *   &sem->wait_q, 0 and NULL.
 */

#ifndef KSEM_STEP_PRED_H_
#define KSEM_STEP_PRED_H_

#include <limits.h>
#include <stdbool.h>

#ifndef KSEM_CHECK
#define KSEM_CHECK(cond, msg) (cond)
#endif

/** Bound of the abstract wait queue. */
#define KSEM_MAXQ 3
/** Bound of the call log of one step. */
#define KSEM_MAXLOG 6

/** UMax of the model: the largest value of unsigned int. */
#define KSEM_UMAX UINT_MAX

/** OK of the model (swap return value of a woken thread). */
#define KSEM_OK 0

/** Idle of the model: no thread. The threads of a wait queue are not Idle. */
#define KSEM_IDLE (-1)

/** PollSemAvailable of the model (K_POLL_STATE_SEM_AVAILABLE). */
#define KSEM_POLL_SEM_AVAILABLE 2

/** Abstract state of one semaphore (the TLA+ variables count, limit, waitq). */
struct ksem_abs {
	unsigned int count;
	unsigned int limit;
	unsigned int waitq_len;
	int waitq[KSEM_MAXQ];
};

/** The functions of the calls (LockFn, UnlockFn, ReschedFn, PendFn, WakeFn, PollFn). */
enum ksem_fn {
	KSEM_FN_LOCK,
	KSEM_FN_UNLOCK,
	KSEM_FN_RESCHED,
	KSEM_FN_PEND,
	KSEM_FN_WAKE,
	KSEM_FN_POLL,
};

/** The timeout of a take (Timeouts of KSem). */
enum ksem_timeout {
	KSEM_TO_NO_WAIT,
	KSEM_TO_FOREVER,
	KSEM_TO_TICKS,
};

/** -EBUSY of the model. */
#define KSEM_EBUSY (-16)

/** One call of a step: Waitable!Call(fn, o, arg, ret, res, t). */
struct ksem_call {
	enum ksem_fn fn;
	int arg;
	int ret;
	unsigned int res;
	int thread;
	/* obj = o: the pointer arguments are the ones of the object */
	bool args_ok;
};

/** Observation of one call (the TLA+ variable obs). */
struct ksem_obs {
	/* obs.calls: the number of calls, and the first KSEM_MAXLOG of them */
	unsigned int n_calls;
	struct ksem_call calls[KSEM_MAXLOG];
	/* take: obs.ret, the return value of z_impl_k_sem_take() */
	int ret;
};

/* Inc(c) of the model: unsigned increment with wrap. */
static inline unsigned int ksem_inc(unsigned int c)
{
	return (c == KSEM_UMAX) ? 0U : c + 1U;
}

/* waitq' = Tail(waitq) */
static inline bool ksem_is_tail(const struct ksem_abs *pre, const struct ksem_abs *post)
{
	if (post->waitq_len + 1U != pre->waitq_len) {
		return false;
	}
	for (unsigned int k = 0U; k < post->waitq_len && k + 1U < KSEM_MAXQ; k++) {
		if (post->waitq[k] != pre->waitq[k + 1U]) {
			return false;
		}
	}
	return true;
}

/* UNCHANGED waitq */
static inline bool ksem_same_waitq(const struct ksem_abs *pre, const struct ksem_abs *post)
{
	if (post->waitq_len != pre->waitq_len) {
		return false;
	}
	for (unsigned int k = 0U; k < pre->waitq_len && k < KSEM_MAXQ; k++) {
		if (post->waitq[k] != pre->waitq[k]) {
			return false;
		}
	}
	return true;
}

/* TimeoutArg(to) of the model: the argument of a PendCall. */
static inline int ksem_timeout_arg(enum ksem_timeout to)
{
	return (to == KSEM_TO_FOREVER) ? -1 : (to == KSEM_TO_TICKS) ? 1 : 0;
}

/*
 * One entry of the call log against the expected Call(fn, o, arg, ret, res,
 * t): one check for each field. The index must be below the number of
 * calls (the caller checks it).
 */
#define KSEM_CALL(ok, obs, i, tag, f, a, r, rs, th)                                            \
	do {                                                                                   \
		const struct ksem_call *c_ = &(obs)->calls[(i)];                               \
                                                                                               \
		(ok) &= KSEM_CHECK(c_->fn == (f), tag ": fn");                                 \
		(ok) &= KSEM_CHECK(c_->arg == (a), tag ": arg");                               \
		(ok) &= KSEM_CHECK(c_->ret == (r), tag ": ret");                               \
		(ok) &= KSEM_CHECK(c_->res == (rs), tag ": res");                              \
		(ok) &= KSEM_CHECK(c_->thread == (th), tag ": thread");                        \
		(ok) &= KSEM_CHECK(c_->args_ok, tag ": obj (the arguments)");                  \
	} while (0)

/**
 * KSem!Give(o, a), without the guards r[o].init, CanCall(a) and
 * panic = "none".
 *
 * @param poll_cfg The constant Poll (CONFIG_POLL).
 * @return true if the step (pre, post, obs) is a Give step of the model.
 */
static inline bool ksem_give_step(const struct ksem_abs *pre, const struct ksem_abs *post,
				  const struct ksem_obs *obs, bool poll_cfg)
{
	bool ok = true;

	if (pre->waitq_len > 0U) {
		/* IF waitq # <<>> THEN LET t == Head(waitq) IN */
		ok &= KSEM_CHECK(ksem_is_tail(pre, post), "Give/wake: waitq' = Tail(waitq)");
		ok &= KSEM_CHECK(post->count == pre->count, "Give/wake: UNCHANGED count");
		ok &= KSEM_CHECK(post->limit == pre->limit, "Give/wake: UNCHANGED limit");
		if (!KSEM_CHECK(obs->n_calls == 3U, "Give/wake: obs.calls has 3 entries")) {
			return false;
		}
		KSEM_CALL(ok, obs, 0, "Give/wake: calls[1] = LockCall(o, c0)", KSEM_FN_LOCK, 0, 0,
			  pre->count, KSEM_IDLE);
		KSEM_CALL(ok, obs, 1, "Give/wake: calls[2] = WakeCall(o, OK, TRUE, c0, t)",
			  KSEM_FN_WAKE, KSEM_OK, 1, pre->count, pre->waitq[0]);
		KSEM_CALL(ok, obs, 2, "Give/wake: calls[3] = ReleaseCall(resched, o, c0)",
			  KSEM_FN_RESCHED, 0, 0, pre->count, KSEM_IDLE);
	} else {
		/* ELSE LET newCount == IF count # limit THEN Inc(count) ELSE count IN */
		unsigned int new_count =
			(pre->count != pre->limit) ? ksem_inc(pre->count) : pre->count;
		unsigned int last = poll_cfg ? 3U : 2U;
		/* \E ready \in PollResults(Poll) (PollResults = {FALSE} without Poll) */
		bool ready = false;

		ok &= KSEM_CHECK(post->count == new_count, "Give/count: count' = newCount");
		ok &= KSEM_CHECK(post->limit == pre->limit, "Give/count: UNCHANGED limit");
		ok &= KSEM_CHECK(ksem_same_waitq(pre, post), "Give/count: UNCHANGED waitq");
		if (!KSEM_CHECK(obs->n_calls == last + 1U,
				"Give/count: obs.calls has the entries of the branch")) {
			return false;
		}
		KSEM_CALL(ok, obs, 0, "Give/count: calls[1] = LockCall(o, c0)", KSEM_FN_LOCK, 0, 0,
			  pre->count, KSEM_IDLE);
		KSEM_CALL(ok, obs, 1, "Give/count: calls[2] = WakeCall(o, OK, FALSE, c0, Idle)",
			  KSEM_FN_WAKE, KSEM_OK, 0, pre->count, KSEM_IDLE);
		if (poll_cfg) {
			/* IF Poll: calls[3] = PollCall(o, 2, ready, Res(x1)) */
			ready = obs->calls[2].ret != 0;
			KSEM_CALL(ok, obs, 2, "Give/count: calls[3] = PollCall(o, 2, ready, newCount)",
				  KSEM_FN_POLL, KSEM_POLL_SEM_AVAILABLE, ready ? 1 : 0,
				  new_count, KSEM_IDLE);
		}
		/* ReleaseCall(IF ready THEN resched ELSE unlock, o, Res(x1)) */
		KSEM_CALL(ok, obs, last,
			  "Give/count: last call = ReleaseCall(IF ready THEN resched ELSE unlock)",
			  ready ? KSEM_FN_RESCHED : KSEM_FN_UNLOCK, 0, 0, new_count, KSEM_IDLE);
	}

	return ok;
}

/**
 * KSem!Take(o, a, to), without the guards r[o].init, CanCall(a) and
 * panic = "none", and with TakeReturn for the return value after a wait.
 *
 * @param to The timeout of the call.
 * @return true if the step (pre, post, obs) is a Take step of the model.
 */
static inline bool ksem_take_step(const struct ksem_abs *pre, const struct ksem_abs *post,
				  const struct ksem_obs *obs, enum ksem_timeout to)
{
	bool ok = true;

	ok &= KSEM_CHECK(post->limit == pre->limit, "Take: UNCHANGED limit");
	if (!KSEM_CHECK(obs->n_calls == 2U, "Take: obs.calls has 2 entries")) {
		return false;
	}
	if (pre->count > 0U) {
		/* IF SemAvail(x): count' = count - 1, release unlock, ret OK */
		ok &= KSEM_CHECK(post->count == pre->count - 1U, "Take/avail: count' = count - 1");
		ok &= KSEM_CHECK(ksem_same_waitq(pre, post), "Take/avail: UNCHANGED waitq");
		KSEM_CALL(ok, obs, 0, "Take/avail: calls[1] = LockCall(o, c0)", KSEM_FN_LOCK, 0, 0,
			  pre->count, KSEM_IDLE);
		KSEM_CALL(ok, obs, 1, "Take/avail: calls[2] = ReleaseCall(unlock, o, c0 - 1)",
			  KSEM_FN_UNLOCK, 0, 0, pre->count - 1U, KSEM_IDLE);
		ok &= KSEM_CHECK(obs->ret == KSEM_OK, "Take/avail: obs.ret = OK");
	} else if (to == KSEM_TO_NO_WAIT) {
		/* ELSE IF to = NO_WAIT: no change, release unlock, ret EBUSY */
		ok &= KSEM_CHECK(post->count == pre->count, "Take/busy: UNCHANGED count");
		ok &= KSEM_CHECK(ksem_same_waitq(pre, post), "Take/busy: UNCHANGED waitq");
		KSEM_CALL(ok, obs, 0, "Take/busy: calls[1] = LockCall(o, c0)", KSEM_FN_LOCK, 0, 0,
			  pre->count, KSEM_IDLE);
		KSEM_CALL(ok, obs, 1, "Take/busy: calls[2] = ReleaseCall(unlock, o, c0)",
			  KSEM_FN_UNLOCK, 0, 0, pre->count, KSEM_IDLE);
		ok &= KSEM_CHECK(obs->ret == KSEM_EBUSY, "Take/busy: obs.ret = EBUSY");
	} else {
		/*
		 * ELSE PendCurr(a, o, to): the release is z_pend_curr() with to.
		 * WQ!Add(a, o), tstate, swapRet := EAGAIN and the timeout are the
		 * scheduler's part (stub contract). sem.c gives only
		 * &sem->wait_q (args_ok of the PendCall).
		 */
		ok &= KSEM_CHECK(post->count == pre->count, "Take/wait: UNCHANGED count");
		KSEM_CALL(ok, obs, 0, "Take/wait: calls[1] = LockCall(o, c0)", KSEM_FN_LOCK, 0, 0,
			  pre->count, KSEM_IDLE);
		/* The ret is the return value of z_pend_curr() (the model has 0, TakeReturn) */
		KSEM_CALL(ok, obs, 1, "Take/wait: calls[2] = PendCall(o, to, c0)", KSEM_FN_PEND,
			  ksem_timeout_arg(to), obs->calls[1].ret, pre->count, KSEM_IDLE);
		/* TakeReturn: obs.ret = swapRet[t], the value of z_pend_curr() */
		ok &= KSEM_CHECK(obs->ret == obs->calls[1].ret, "Take/return: obs.ret = swapRet");
	}

	return ok;
}

#endif /* KSEM_STEP_PRED_H_ */
