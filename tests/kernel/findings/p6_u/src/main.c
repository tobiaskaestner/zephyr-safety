/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * Finding P6-u: z_waitq_init() of an object with waiters is undefined
 * behavior, and no document forbids it (register:
 * claude/kernel-unit/tla/findings.md, configuration MCScheduler_p6_init).
 *
 * Trace (2 steps): a thread waits on o1; the thread that runs then calls
 * the init function of o1, here k_sem_init(). k_sem_init() calls
 * z_waitq_init() (sem.c:62), which sets the wait queue to empty without a
 * look at the waiters (wait_q.h:41-47 scalable, 88-91 simple). The waiters
 * keep pended_on and the pending state.
 *
 * Effects (register):
 * 1. No wake of the object finds the old waiters: a K_FOREVER waiter waits
 *    for ever (test 1).
 * 2. A later timeout of an old waiter calls _priq_wait_remove() on a node
 *    that the new queue does not hold. With the simple wait queue (dlist),
 *    sys_dlist_remove() writes the neighbours of the node: the reset head.
 *    The head of the new queue then loses its own waiters (test 2: a new
 *    K_FOREVER waiter does not wake on a give). With the scalable wait queue
 *    (rbtree), rb_remove() of a node that is not in the tree returns
 *    without a change (lib/utils/rb.c:380-384), so test 2 is expected to
 *    pass there.
 *
 * Requirement (property NoUndefined, a condition of use without a source
 * document): no undefined behavior. The tests assert the defined result: a
 * give after the init wakes the waiter. They fail while the finding is
 * open.
 *
 * Containment: the test thread detects a hang with a timeout, and checks
 * the wait queue after each event. A fatal error prints a result line and
 * halts the app, so a run never hangs.
 */

#include <string.h>

#include <zephyr/kernel.h>
#include <zephyr/fatal.h>
#include <zephyr/ztest.h>

#include <findings/fa.h>

#define ID "P6-u"
#define STACK 1024
#define OLD_TIMEOUT_MS 50

K_THREAD_STACK_DEFINE(w1_stack, STACK);
K_THREAD_STACK_DEFINE(w3_stack, STACK);
static struct k_thread w1, w3;
static struct k_sem s, w1_done, w3_done;
static volatile int w1_ret, w3_ret;

static void w1_entry(void *timeout_ms, void *b, void *c)
{
	int ms = (int)(intptr_t)timeout_ms;

	w1_ret = k_sem_take(&s, (ms < 0) ? K_FOREVER : K_MSEC(ms));
	k_sem_give(&w1_done);
}

static void w3_entry(void *a, void *b, void *c)
{
	w3_ret = k_sem_take(&s, K_FOREVER);
	k_sem_give(&w3_done);
}

/*
 * The public struct k_sem holds the wait queue. Read its head only to
 * report the state of the queue (no kernel header is necessary).
 */
static const char *queue_state(void)
{
#ifdef CONFIG_WAITQ_SCALABLE
	return (s.wait_q.waitq.tree.root == NULL) ? "empty" : "not_empty";
#else
	sys_dlist_t *h = &s.wait_q.waitq;

	if (h->head == h && h->tail == h) {
		return "empty";
	}
	if (h->head == h || h->tail == h) {
		return "inconsistent";
	}
	return "not_empty";
#endif
}

static void reset(void)
{
	k_sem_init(&s, 0, 1);
	k_sem_init(&w1_done, 0, 1);
	k_sem_init(&w3_done, 0, 1);
	w1_ret = 1;
	w3_ret = 1;
}

ZTEST_EXPECT_FAIL(p6_u, test_1_give_after_reinit_wakes_old_waiter);
ZTEST(p6_u, test_1_give_after_reinit_wakes_old_waiter)
{
	reset();

	/* The test thread has priority 10: w1 runs at once and waits. */
	k_thread_create(&w1, w1_stack, STACK, w1_entry, (void *)(intptr_t)-1, NULL, NULL, 0, 0,
			K_NO_WAIT);
	FA_REQUIRE(ID, strstr(fa_state(&w1), "pending") != NULL, "w1 does not wait: %s",
		   fa_state(&w1));

	k_sem_init(&s, 0, 1); /* the init with a waiter */
	const char *q_init = queue_state();

	k_sem_give(&s);
	int woke = k_sem_take(&w1_done, K_MSEC(200));
	unsigned int count = k_sem_count_get(&s);
	char state[32];

	strncpy(state, fa_state(&w1), sizeof(state) - 1);
	state[sizeof(state) - 1] = '\0';

	fa_result(ID, woke != 0,
		  "test=forever_waiter_after_init woke=%d queue_after_init=%s count_after_give=%u "
		  "waiter_state=%s",
		  woke == 0, q_init, count, state);

	/* Clean up: the abort removes w1 from the old queue. */
	k_thread_abort(&w1);
	FA_REQUIRE(ID, k_thread_join(&w1, K_SECONDS(1)) == 0, "w1 did not end");
	fa_info(ID, "test=forever_waiter_after_init queue_after_abort=%s", queue_state());

	zassert_ok(woke, "the waiter did not wake: it waits on a queue that no longer holds it");
}

#ifndef CONFIG_WAITQ_SCALABLE
ZTEST_EXPECT_FAIL(p6_u, test_2_timeout_of_old_waiter_keeps_new_waiter);
#endif
ZTEST(p6_u, test_2_timeout_of_old_waiter_keeps_new_waiter)
{
	reset();

	/* w1 waits with a timeout on the old queue. */
	k_thread_create(&w1, w1_stack, STACK, w1_entry, (void *)(intptr_t)OLD_TIMEOUT_MS, NULL,
			NULL, 0, 0, K_NO_WAIT);
	k_sem_init(&s, 0, 1); /* the init with a waiter */

	/* w3 waits on the new queue. */
	k_thread_create(&w3, w3_stack, STACK, w3_entry, NULL, NULL, NULL, 0, 0, K_NO_WAIT);
	const char *q_before = queue_state();

	FA_REQUIRE(ID, strcmp(q_before, "not_empty") == 0, "w3 is not in the queue: %s",
		   q_before);

	/* The timeout of w1 removes w1 from a queue that does not hold it. */
	FA_REQUIRE(ID, k_sem_take(&w1_done, K_MSEC(OLD_TIMEOUT_MS * 4)) == 0,
		   "w1 did not time out");
	const char *q_after = queue_state();
	char w3_state[32];

	strncpy(w3_state, fa_state(&w3), sizeof(w3_state) - 1);
	w3_state[sizeof(w3_state) - 1] = '\0';

	k_sem_give(&s);
	int woke = k_sem_take(&w3_done, K_MSEC(200));
	unsigned int count = k_sem_count_get(&s);

	fa_result(ID, woke != 0,
		  "test=timeout_of_old_waiter w1_ret=%d queue_before_timeout=%s "
		  "queue_after_timeout=%s w3_state_after_timeout=%s new_waiter_woke=%d "
		  "count_after_give=%u",
		  w1_ret, q_before, q_after, w3_state, woke == 0, count);

	/* Clean up. */
	k_thread_abort(&w3);
	FA_REQUIRE(ID, k_thread_join(&w3, K_SECONDS(1)) == 0, "w3 did not end");
	FA_REQUIRE(ID, k_thread_join(&w1, K_SECONDS(1)) == 0, "w1 did not end");
	fa_info(ID, "test=timeout_of_old_waiter queue_after_cleanup=%s", queue_state());

	zassert_ok(woke, "the new waiter did not wake after the timeout of the old waiter");
}

/* Containment: a fatal error ends the app with a clear result. */
void k_sys_fatal_error_handler(unsigned int reason, const struct arch_esf *esf)
{
	ARG_UNUSED(esf);
	printk("FINDING %s: REPRODUCED test=fatal reason=%u thread=%p\n", ID, reason,
	       k_current_get());
	fa_end(ID);
	k_fatal_halt(reason);
}

static void *setup(void)
{
	fa_init(ID);
	return NULL;
}

static void teardown(void *f)
{
	fa_end(ID);
}

ZTEST_SUITE(p6_u, NULL, setup, NULL, NULL, teardown);
