/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * Delay trials: how long does a ready thread of higher priority wait, and
 * what ends the wait?
 *
 * A trial has two sides:
 *
 * - The actor (the thread that runs) does the operation that makes the
 *   higher thread ready, then calls fa_watch_spin(). fa_watch_spin() spins
 *   with interrupts on until the higher thread has run, or until a time
 *   limit.
 * - The observer (the higher thread) calls fa_watch_mark() as the first
 *   action after its wait returns.
 *
 * The end modes:
 *
 * - FA_END_NATURAL: nothing else happens. The next interrupt exit ends the
 *   delay. The only enabled interrupt is SysTick (see the IRQS line of the
 *   app), so the delay ends at the next SysTick interrupt.
 * - FA_END_SPARE_IRQ: the actor sets the spare interrupt line pending after
 *   CONFIG_FA_SPARE_AFTER_US. The ISR does nothing. If its exit ends the
 *   delay, each interrupt exit is a reschedule point.
 *
 * The cause of the end is the most recent interrupt before the switch: the
 * SysTick reload (fa_systick_age() at the switch) or the spare ISR.
 */

#ifndef FINDINGS_WATCH_H_
#define FINDINGS_WATCH_H_

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

enum fa_end_mode {
	FA_END_NATURAL,
	FA_END_SPARE_IRQ,
	FA_END_MODES,
};

enum fa_end_cause {
	FA_CAUSE_IN_CALL,   /* the switch came before the operation returned */
	FA_CAUSE_SYSTICK,   /* the SysTick interrupt came just before the switch */
	FA_CAUSE_SPARE_IRQ, /* the spare ISR came just before the switch */
	FA_CAUSE_OTHER,     /* a switch with no known interrupt before it */
	FA_CAUSE_NONE,      /* no switch until the time limit */
	FA_CAUSES,
};

struct fa_trial {
	enum fa_end_mode mode;
	enum fa_end_cause cause;
	uint32_t delay_cyc;   /* operation end -> first action of the observer */
	uint32_t systick_age; /* cycles since the SysTick reload, at the switch */
	uint32_t spare_age;   /* cycles since the spare ISR, at the switch */
};

struct fa_trial_stats {
	uint32_t n;
	uint32_t cause_n[FA_CAUSES];
	uint32_t delayed;     /* trials with a delay (not IN_CALL) */
	uint32_t min_cyc;     /* of the delayed trials that switched */
	uint32_t max_cyc;
	uint64_t sum_cyc;
	uint32_t switched;    /* delayed trials with a switch before the limit */
};

/** Connect the spare ISR. Call once, before the first trial. */
void fa_watch_init(void);

/** Clear the state before a trial. The actor calls it before the operation. */
void fa_watch_arm(void);

/** The observer calls it as its first action. */
void fa_watch_mark(void);

/** True if the observer has run since fa_watch_arm(). */
bool fa_watch_seen(void);

/**
 * The actor calls it at once after the operation. Spin until the observer
 * has run or until CONFIG_FA_WATCH_LIMIT_MS. Fill in the trial.
 *
 * @param op_end fa_cyc() at the return of the operation.
 */
void fa_watch_spin(enum fa_end_mode mode, uint32_t op_end, struct fa_trial *t);

/** Add a trial to the statistics. */
void fa_trial_add(struct fa_trial_stats *s, const struct fa_trial *t);

/** Print one FA-TRIAL line. */
void fa_trial_print(const char *id, const char *test, int i, const struct fa_trial *t);

/** Print the result line of a delay test. The test gives the verdict. */
void fa_trial_result(const char *id, const char *test, enum fa_end_mode mode,
		     const struct fa_trial_stats *s, bool reproduced);

/**
 * One trial of an app. It does the operation op in end mode mode and fills
 * in t (with fa_watch_spin()).
 */
typedef void (*fa_trial_fn)(int op, enum fa_end_mode mode, struct fa_trial *t);

/**
 * Run CONFIG_FA_TRIALS trials of fn for each end mode. Print one FA-TRIAL
 * line for each trial. Fill in the statistics of each mode.
 */
void fa_run_trials(const char *id, const char *test, int op, fa_trial_fn fn,
		   struct fa_trial_stats stats[FA_END_MODES]);

const char *fa_mode_name(enum fa_end_mode mode);
const char *fa_cause_name(enum fa_end_cause cause);

#ifdef __cplusplus
}
#endif

#endif /* FINDINGS_WATCH_H_ */
