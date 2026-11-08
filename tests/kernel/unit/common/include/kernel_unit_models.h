/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/**
 * @defgroup kernel_unit_models Models of the layers below
 * @ingroup kernel_unit_tests
 * @brief Shared custom fakes with state, and shared checks of the unit tests.
 *
 * A model is a custom fake (@c custom_fake of FFF) with a small state. It
 * gives the unit under test the inputs of one design rule. Each model states
 * an assumption about the layer below the unit, for example about the
 * scheduler. The tests of a unit are correct only if the layer below meets
 * this assumption. The real behavior of the layer below is the subject of its
 * own unit test. The section "Assumption" of each model gives the assumption.
 *
 * The header also has the shared checks: the lock invariant, the ISR refusal
 * of the scheduler and the object checks of the system calls.
 *
 * Rules for the use:
 *
 * - Include this header in the test source after kernel_unit.h. All functions
 *   are static inline, and the state is static data of the test source. Thus
 *   an application links only the fake groups that its unit needs. A model
 *   of a fake group that the application does not link is not emitted.
 * - A model replaces @c return_val of its fake. A test that needs a plain
 *   return value sets @c custom_fake to NULL.
 * - The fake groups reset the fakes before each test, so each test installs
 *   the models that it needs. The functions that install a model also set
 *   the state of the model.
 * - Without @kconfig{CONFIG_MULTITHREADING}, a failed @c zassert_*() returns
 *   from the function. Thus the checks of this header return no value.
 *
 * @{
 */

#ifndef KERNEL_UNIT_MODELS_H_
#define KERNEL_UNIT_MODELS_H_

#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>
#include <zephyr/kernel.h>
#include <zephyr/arch/cpu.h>
#include <zephyr/sys/util.h>
#include <kernel_unit.h>
#include <kernel_arch_interface.h>
#include <ksched.h>
#include <fakes/fatal.h>
#ifdef CONFIG_USERSPACE
#include <zephyr/internal/syscall_handler.h>
#endif
#ifdef CONFIG_ASSERT
#include <fakes/assert.h>
#endif

#ifdef __cplusplus
extern "C" {
#endif

/**
 * @name Lock spies
 *
 * The spies replace the fakes of the lock and of two release paths:
 * unit_arch_irq_lock(), unit_arch_irq_unlock() and z_reschedule(). Each spy
 * calls an observer function of the test. The observer records the state of
 * the object at the call. Thus a test sees which changes of the object occur
 * while the unit holds the lock.
 *
 * Assumption: k_spin_lock() calls arch_irq_lock() once and returns its key.
 * k_spin_unlock() and z_reschedule() release the lock. This is true for
 * zephyr/spinlock.h without SMP. The spies do not count the holds of the
 * lock: each lock gives KERNEL_UNIT_IRQ_KEY.
 * @{
 */

/** Observer function of a model: it records the state of the test object. */
typedef void (*kernel_unit_observer_t)(void);

/** Observer at the lock. NULL: no observer. */
static __maybe_unused kernel_unit_observer_t kernel_unit_spy_at_lock;

/** Observer at a release. NULL: no observer. */
static __maybe_unused kernel_unit_observer_t kernel_unit_spy_at_release;

/** Fake unit_arch_irq_lock(): calls the lock observer and returns KERNEL_UNIT_IRQ_KEY. */
static inline unsigned int kernel_unit_lock_spy(void)
{
	if (kernel_unit_spy_at_lock != NULL) {
		kernel_unit_spy_at_lock();
	}

	return KERNEL_UNIT_IRQ_KEY;
}

/** Fake unit_arch_irq_unlock(): calls the release observer. */
static inline void kernel_unit_unlock_spy(unsigned int key)
{
	ARG_UNUSED(key);

	if (kernel_unit_spy_at_release != NULL) {
		kernel_unit_spy_at_release();
	}
}

/** Fake z_reschedule(): calls the release observer. */
static inline void kernel_unit_reschedule_spy(struct k_spinlock *lock, k_spinlock_key_t key)
{
	ARG_UNUSED(lock);
	ARG_UNUSED(key);

	if (kernel_unit_spy_at_release != NULL) {
		kernel_unit_spy_at_release();
	}
}

/**
 * @brief Install the lock spies.
 *
 * The spies replace the fakes unit_arch_irq_lock(), unit_arch_irq_unlock()
 * and z_reschedule(). A test that does not want to observe z_reschedule()
 * sets @c z_reschedule_fake.custom_fake to NULL after this call.
 *
 * @param at_lock Observer at the lock, or NULL.
 * @param at_release Observer at a release, or NULL.
 */
static inline void kernel_unit_spy_on_lock(kernel_unit_observer_t at_lock,
					   kernel_unit_observer_t at_release)
{
	kernel_unit_spy_at_lock = at_lock;
	kernel_unit_spy_at_release = at_release;
	unit_arch_irq_lock_fake.custom_fake = kernel_unit_lock_spy;
	unit_arch_irq_unlock_fake.custom_fake = kernel_unit_unlock_spy;
	z_reschedule_fake.custom_fake = kernel_unit_reschedule_spy;
}

/** @} */

/**
 * @name Lock invariant
 *
 * The lock invariant of one operation: the operation locks the lock of the
 * object once, as its first call to the layers below. It releases the lock
 * once, with the key of the lock, in one of three ways. The release is its
 * last call to the layers below.
 *
 * The check reads the fakes unit_arch_irq_lock(), unit_arch_irq_unlock(),
 * z_reschedule() and z_pend_curr() and the call history. It works with the
 * lock spies and with plain fakes. It does not work
 * with nested locks: count them in the test. It does not apply to a call of
 * z_pend_curr() that the fake refuses in an ISR: this call does not release
 * the lock.
 * @{
 */

/** The way an operation releases the lock. */
enum kernel_unit_release {
	/** k_spin_unlock(): the operation does not reschedule. */
	KERNEL_UNIT_RELEASED_BY_UNLOCK,
	/** z_reschedule(): the operation woke a thread. */
	KERNEL_UNIT_RELEASED_BY_RESCHEDULE,
	/** z_pend_curr(): the current thread waits. */
	KERNEL_UNIT_RELEASED_BY_PEND,
};

/** Filter of calls: return true if the check permits a call to @p fn. */
typedef bool (*kernel_unit_call_filter_t)(fff_function_t fn);

/** The lock invariant of one operation, with the permitted variations. */
struct kernel_unit_lock_rule {
	/** The lock that z_reschedule() and z_pend_curr() get. */
	const struct k_spinlock *lock;
	/** The way the operation releases the lock. */
	enum kernel_unit_release how;
	/**
	 * Calls before the lock that the check permits, for example the ISR
	 * check of an __ASSERT(). NULL: the lock is the first call.
	 */
	kernel_unit_call_filter_t before_lock;
	/**
	 * The only call after z_pend_curr(), for example k_mutex_lock() in
	 * k_condvar_wait(). NULL: the release is the last call.
	 */
	fff_function_t after_pend;
};

/** Call filter that permits each call. */
static inline bool kernel_unit_any_call(fff_function_t fn)
{
	ARG_UNUSED(fn);

	return true;
}

/** Return the number of releases: calls of unlock, z_reschedule() and z_pend_curr(). */
static inline unsigned int kernel_unit_release_count(void)
{
	return unit_arch_irq_unlock_fake.call_count + z_reschedule_fake.call_count +
	       z_pend_curr_fake.call_count;
}

/**
 * @brief Assert the lock invariant of one operation.
 *
 * @param rule The lock, the way of the release and the permitted variations.
 */
static inline void kernel_unit_assert_lock_rule(const struct kernel_unit_lock_rule *rule)
{
	fff_function_t calls[FFF_CALL_HISTORY_LEN];
	size_t n = kernel_unit_history(calls, ARRAY_SIZE(calls));
	int lock_index = kernel_unit_history_index(KERNEL_UNIT_FN(unit_arch_irq_lock), 0);
	int last = (int)n - 1;
	fff_function_t release;

	zassert_equal(unit_arch_irq_lock_fake.call_count, 1, "the lock was locked %u times",
		      unit_arch_irq_lock_fake.call_count);
	zassert_equal(kernel_unit_release_count(), 1, "the lock was released %u times",
		      kernel_unit_release_count());
	if (rule->before_lock == NULL) {
		zassert_equal(lock_index, 0, "the lock is not the first call");
	} else {
		zassert_true(lock_index >= 0, "no lock");
		for (int i = 0; i < lock_index; i++) {
			zassert_true(rule->before_lock(calls[i]), "call %d comes before the lock",
				     i);
		}
	}

	switch (rule->how) {
	case KERNEL_UNIT_RELEASED_BY_UNLOCK:
		zassert_equal(unit_arch_irq_unlock_fake.call_count, 1);
		zassert_equal(unit_arch_irq_unlock_fake.arg0_val, KERNEL_UNIT_IRQ_KEY);
		release = KERNEL_UNIT_FN(unit_arch_irq_unlock);
		break;
	case KERNEL_UNIT_RELEASED_BY_RESCHEDULE:
		zassert_equal(z_reschedule_fake.call_count, 1);
		zassert_equal_ptr(z_reschedule_fake.arg0_val, rule->lock);
		zassert_equal((unsigned int)z_reschedule_fake.arg1_val.key, KERNEL_UNIT_IRQ_KEY);
		release = KERNEL_UNIT_FN(z_reschedule);
		break;
	case KERNEL_UNIT_RELEASED_BY_PEND:
	default:
		zassert_equal(z_pend_curr_fake.call_count, 1);
		zassert_equal_ptr(z_pend_curr_fake.arg0_val, rule->lock);
		zassert_equal((unsigned int)z_pend_curr_fake.arg1_val.key, KERNEL_UNIT_IRQ_KEY);
		release = KERNEL_UNIT_FN(z_pend_curr);
		if (rule->after_pend != NULL) {
			zassert_equal(kernel_unit_history_index(rule->after_pend, 0), last,
				      "the call after z_pend_curr() is not the last call");
			last--;
		}
		break;
	}

	zassert_equal(kernel_unit_history_index(release, 0), last,
		      "the release of the lock is not at the expected position");
}

/**
 * @brief Assert the lock invariant: the lock is the first call, the release the last call.
 *
 * @param lock_ The lock of the object (a pointer).
 * @param how_ The way of the release (enum kernel_unit_release).
 */
#define kernel_unit_assert_lock_released_once(lock_, how_)                                         \
	kernel_unit_assert_lock_rule(                                                              \
		&(const struct kernel_unit_lock_rule){.lock = (lock_), .how = (how_)})

/** @} */

/**
 * @name Scheduler refusal in an ISR
 *
 * The fake z_pend_curr() refuses a call from an ISR, as the real function
 * does (kernel/sched.c). The refusal is in the fake itself, before its
 * custom fake. Thus each model of z_pend_curr() in this header and in the
 * test sources gets it. The shadow ksched.h describes the refusal.
 *
 * In an ISR, the fake does the assertion hook (with
 * @kconfig{CONFIG_ASSERT}) and the panic z_fatal_error(K_ERR_KERNEL_PANIC,
 * NULL). It makes no other change. The fake z_fatal_error() returns, and the
 * fake z_pend_curr() returns KERNEL_UNIT_PEND_REFUSED (-EAGAIN, a timeout).
 * The real z_pend_curr() does not return. A test that lets an ISR reach
 * z_pend_curr() calls kernel_unit_expect_pend_refusal() first. Otherwise the
 * fake fails the test.
 *
 * Assumption: z_pend_curr() reads arch_is_in_isr() first. In an ISR, it
 * asserts, panics and does not return. It does not release the lock and
 * does not pend a thread.
 * @{
 */

/** Let the fake z_pend_curr() refuse a call from an ISR without a failed test. */
static inline void kernel_unit_expect_pend_refusal(void)
{
	kernel_unit_pend_refusal.expected = true;
}

/* Return the position of the last call of @p fn in @p calls before @p end, or -1. */
static inline int kernel_unit_last_call_before(const fff_function_t *calls, int end,
					       fff_function_t fn)
{
	for (int i = end - 1; i >= 0; i--) {
		if (calls[i] == fn) {
			return i;
		}
	}

	return -1;
}

/**
 * @brief Assert that the scheduler refused one call of z_pend_curr() from an ISR with a panic.
 *
 * The check asserts one refusal and one panic, z_fatal_error() with
 * K_ERR_KERNEL_PANIC and NULL. In the call history, the panic comes after
 * the last call of z_pend_curr() before it. With @kconfig{CONFIG_ASSERT}, a
 * failed assertion comes between the two calls.
 */
static inline void kernel_unit_assert_pend_refused(void)
{
	fff_function_t calls[FFF_CALL_HISTORY_LEN];
	int n = (int)kernel_unit_history(calls, ARRAY_SIZE(calls));
	int panic = kernel_unit_last_call_before(calls, n, KERNEL_UNIT_FN(z_fatal_error));
	int pend = kernel_unit_last_call_before(calls, MAX(panic, 0), KERNEL_UNIT_FN(z_pend_curr));

	zassert_equal(kernel_unit_pend_refusal.count, 1, "%u refusals of z_pend_curr()",
		      kernel_unit_pend_refusal.count);
	zassert_equal(z_fatal_error_fake.call_count, 1, "%u fatal errors",
		      z_fatal_error_fake.call_count);
	zassert_equal(z_fatal_error_fake.arg0_val, K_ERR_KERNEL_PANIC);
	zassert_is_null(z_fatal_error_fake.arg1_val);
	zassert_true(panic >= 0, "no panic in the call history");
	zassert_true(pend >= 0, "no z_pend_curr() before the panic");
#ifdef CONFIG_ASSERT
	int hook = kernel_unit_last_call_before(calls, panic, KERNEL_UNIT_FN(assert_post_action));

	zassert_true(hook > pend, "no failed assertion between z_pend_curr() and the panic");
#endif
}

/** @} */

#ifdef CONFIG_USERSPACE
/**
 * @name Object checks of the system calls
 *
 * The system call checks call the fakes k_object_find() and
 * k_object_validation_check() of the shadow
 * zephyr/internal/syscall_handler.h. A failed check calls the fake
 * unit_syscall_oops(). These helpers set the result of the checks and
 * assert their arguments.
 * @{
 */

/** The kernel object that the fake k_object_find() returns. */
static __maybe_unused struct k_object kernel_unit_kobject;

/** Make the object checks pass. */
static inline void kernel_unit_pass_object_check(void)
{
	k_object_find_fake.return_val = &kernel_unit_kobject;
	k_object_validation_check_fake.return_val = 0;
}

/** Make the object checks fail. */
static inline void kernel_unit_fail_object_check(void)
{
	k_object_find_fake.return_val = &kernel_unit_kobject;
	k_object_validation_check_fake.return_val = -EBADF;
}

/**
 * @brief Assert the arguments of object check number @p n (0 is the first check).
 *
 * @param n The number of the check.
 * @param obj The object.
 * @param otype The object type.
 * @param init The expected initialization state.
 */
static inline void kernel_unit_assert_object_check_n(unsigned int n, const void *obj,
						     enum k_objects otype,
						     enum _obj_init_check init)
{
	zassert_equal_ptr(k_object_find_fake.arg0_history[n], obj);
	zassert_equal_ptr(k_object_validation_check_fake.arg0_history[n], &kernel_unit_kobject);
	zassert_equal_ptr(k_object_validation_check_fake.arg1_history[n], obj);
	zassert_equal(k_object_validation_check_fake.arg2_history[n], otype);
	zassert_equal(k_object_validation_check_fake.arg3_history[n], init);
}

/**
 * @brief Assert one object check with these arguments, and no oops.
 *
 * @param obj The object.
 * @param otype The object type.
 * @param init The expected initialization state.
 */
static inline void kernel_unit_assert_object_check(const void *obj, enum k_objects otype,
						   enum _obj_init_check init)
{
	zassert_equal(k_object_find_fake.call_count, 1);
	zassert_equal(k_object_validation_check_fake.call_count, 1);
	kernel_unit_assert_object_check_n(0, obj, otype, init);
	zassert_equal(unit_syscall_oops_fake.call_count, 0);
}

/** @} */
#endif /* CONFIG_USERSPACE */

#ifdef __cplusplus
}
#endif

/** @} */

#endif /* KERNEL_UNIT_MODELS_H_ */
