/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * Race harness: shows a finding that occurs only when an interrupt comes in
 * a short window (for example SW-1; later F1 and F6 of the register).
 *
 * Parts:
 *
 * - Timer: a hardware timer of the board (port_*.c) at the core clock. It
 *   calls a function of the app from its ISR, either once at a set time
 *   (fa_tim_once(), for a sweep of the offset) or periodically with a mean
 *   period and a uniform jitter (fa_race_start()). The ISR is a regular
 *   ISR (IRQ_CONNECT), so it ends with z_arm_int_exit() like each ISR of a
 *   driver. The jitter makes the phase of the interrupt uniform relative to
 *   the loop of the threads.
 * - Counters: ISRs, loops of the thread under test, hits, and the wait of
 *   the victim thread (from the ISR to its first action) for hits and for
 *   other wakes.
 * - Stop rule: stop at CONFIG_FA_RACE_MAX_HITS hits or after
 *   CONFIG_FA_RACE_LIMIT_S seconds, whichever comes first. The ISR checks
 *   the time, so a stop also comes if the threads no longer loop.
 * - Output: a progress line every CONFIG_FA_RACE_REPORT_S seconds and one
 *   result line with the rate (hits per hour):
 *
 *   FINDING <id>: RACE hits=.. elapsed_s=.. rate_per_h=.. isrs=.. loops=..
 *
 * The app owns the threads, the detection of a hit and the verdict.
 */

#ifndef FINDINGS_RACE_H_
#define FINDINGS_RACE_H_

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/** The function that the timer ISR calls. */
typedef void (*fa_tim_fn)(void);

/* Board port (common/src/port_<soc>.c). */

/** Start the timer (free running at fa_tim_hz()) and connect its ISR. */
int fa_tim_init(fa_tim_fn fn);

/** Counter of the timer. */
uint32_t fa_tim_now(void);

/** Frequency of the timer in Hz. */
uint32_t fa_tim_hz(void);

/** Call fn once, when the counter reaches at. */
void fa_tim_once(uint32_t at);

/** Call fn periodically: period_cyc +- a uniform jitter of jitter_cyc. */
void fa_tim_periodic(uint32_t period_cyc, uint32_t jitter_cyc);

/** Stop the calls. */
void fa_tim_stop(void);

/* Harness. */

struct fa_race_stats {
	uint32_t isrs;
	uint32_t loops;
	uint32_t hits;
	uint32_t elapsed_ms;
	uint32_t wait_hit_max_cyc;   /* victim wait after the ISR, hits */
	uint64_t wait_hit_sum_cyc;
	uint32_t wait_other_max_cyc; /* victim wait after the ISR, other wakes */
	bool by_hits;                /* the stop came from the hit limit */
};

/** Start a run: clear the counters and start the periodic timer. */
void fa_race_start(const char *id);

/** The app calls it at the start of its timer function (in the ISR). */
void fa_race_isr(void);

/** Number of ISRs so far. */
uint32_t fa_race_isrs(void);

/** Cycle stamp (fa_cyc()) of the last ISR. */
uint32_t fa_race_isr_cyc(void);

/** The thread under test calls it once in each loop. */
void fa_race_loop(void);

/** The detector calls it for each hit. */
void fa_race_hit(void);

/** The victim calls it when it runs after an ISR: its wait in cycles. */
void fa_race_wait(uint32_t wait_cyc, bool hit);

/** True when the stop rule applies. */
bool fa_race_done(void);

/** Stop the timer and fill in the statistics. */
void fa_race_stop(struct fa_race_stats *st);

/** Print the RACE result line. */
void fa_race_report(const char *id, const struct fa_race_stats *st);

#ifdef __cplusplus
}
#endif

#endif /* FINDINGS_RACE_H_ */
