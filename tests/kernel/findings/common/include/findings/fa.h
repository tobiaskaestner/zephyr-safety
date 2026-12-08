/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * Shared code of the finding apps (tests/kernel/findings).
 *
 * Each app shows one finding of the TLA+ register on the real kernel. The
 * apps observe the kernel only through public APIs, the DWT cycle counter
 * and the SysTick registers. They do not patch the kernel.
 *
 * Console lines that a script reads:
 *
 *   FINDING-APP <id> BEGIN key=value ...   configuration of the image
 *   FINDING <id>: <RESULT> key=value ...   one line for each result
 *   FA-EV <id> <index> <cycle> <tag> <arg> one line for each event
 *   FINDING-APP <id> END                   end of the suite
 *
 * RESULT is REPRODUCED, NOT_REPRODUCED, or INFO (a measurement without a
 * verdict).
 */

#ifndef FINDINGS_FA_H_
#define FINDINGS_FA_H_

#include <stdbool.h>
#include <stdint.h>

#include <zephyr/kernel.h>
#include <zephyr/sys/printk.h>
#include <zephyr/ztest.h>

#ifdef __cplusplus
extern "C" {
#endif

/*
 * A spare interrupt line. No driver of the image uses it, so an app can set
 * it pending with NVIC_SetPendingIRQ() and connect its own ISR.
 */
#if defined(CONFIG_SOC_SERIES_STM32G4X)
#define FA_SPARE_IRQ 76 /* SAI1_IRQn: the SAI1 unit stays off */
#elif defined(CONFIG_SOC_TI_LM3S6965)
#define FA_SPARE_IRQ 40 /* no peripheral of the QEMU model uses it */
#else
#error "no spare interrupt line is known for this SoC"
#endif

/* The default priority of a kernel-aware interrupt (below the IRQ lock). */
#define FA_SPARE_PRIO 2

/* Ring buffer of events. One event is a cycle stamp, a tag and an argument. */
struct fa_event {
	uint32_t cyc;
	uint16_t tag;
	uint16_t arg;
};

/**
 * Start the cycle counter and print the BEGIN line of the app.
 *
 * Use the DWT cycle counter if it counts (Cortex-M3/M4 hardware). Use
 * k_cycle_get_32() if it does not count (for example QEMU).
 */
void fa_init(const char *id);

/** Print the END line of the app. */
void fa_end(const char *id);

/** Current cycle count (DWT, or k_cycle_get_32() as a fallback). */
uint32_t fa_cyc(void);

/** Frequency of fa_cyc() in Hz. */
uint32_t fa_cyc_hz(void);

/** Convert cycles of fa_cyc() to microseconds. */
uint32_t fa_cyc_to_us(uint32_t cyc);

/** Convert microseconds to cycles of fa_cyc(). */
uint32_t fa_us_to_cyc(uint32_t us);

/** Clear the event ring buffer. */
void fa_ev_clear(void);

/** Add an event. Safe in a thread and in an ISR. */
void fa_ev(uint16_t tag, uint16_t arg);

/** Number of events in the ring buffer (at most its size). */
int fa_ev_count(void);

/** Event number i, or NULL. */
const struct fa_event *fa_ev_get(int i);

/** Index of the first event with the tag, or -1. */
int fa_ev_index(uint16_t tag);

/**
 * Print each event as an FA-EV line. names[tag] is the name of a tag
 * (names can be NULL).
 */
void fa_ev_dump(const char *id, const char *const *names, int n_names);

/**
 * The events as one word for a result line: "name:arg,name:arg,...".
 * The text is in a static buffer.
 */
const char *fa_ev_order(const char *const *names, int n_names);

/**
 * Print a result line: "FINDING <id>: <REPRODUCED|NOT_REPRODUCED> <text>".
 * The text is a printf format.
 */
void fa_result(const char *id, bool reproduced, const char *fmt, ...);

/** Print an INFO line: "FINDING <id>: INFO <text>". */
void fa_info(const char *id, const char *fmt, ...);

/** Cycles since the last reload of the SysTick counter. */
uint32_t fa_systick_age(void);

/**
 * A precondition of a trial. If it is false, print an INVALID line and skip
 * the test. ztest reports a skip of a test with ZTEST_EXPECT_FAIL() as a
 * failure, so a broken setup cannot pass as an expected failure.
 */
#define FA_REQUIRE(id, cond, ...)                                                                  \
	do {                                                                                       \
		if (!(cond)) {                                                                     \
			printk("FINDING %s: INVALID ", id);                                        \
			printk(__VA_ARGS__);                                                       \
			printk("\n");                                                              \
			ztest_test_skip();                                                         \
		}                                                                                  \
	} while (false)

/** Name of the thread state as k_thread_state_str() gives it. */
const char *fa_state(k_tid_t thread);

#ifdef __cplusplus
}
#endif

#endif /* FINDINGS_FA_H_ */
