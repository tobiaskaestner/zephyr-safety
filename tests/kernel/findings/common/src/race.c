/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

#include <zephyr/kernel.h>
#include <zephyr/sys/printk.h>

#include <findings/fa.h>
#include <findings/race.h>

static const char *race_id;
static volatile bool running;
static volatile bool done;
static volatile bool report_due;
static volatile uint32_t isrs;
static volatile uint32_t isr_cyc;
static volatile uint32_t loops;
static volatile uint32_t hits;
static uint32_t isr_limit;       /* ISRs in CONFIG_FA_RACE_LIMIT_S seconds */
static uint32_t isr_report;      /* ISRs in CONFIG_FA_RACE_REPORT_S seconds */
static int64_t start_ms;
static uint32_t wait_hit_max, wait_other_max;
static uint64_t wait_hit_sum;

void fa_race_start(const char *id)
{
	race_id = id;
	isrs = 0;
	loops = 0;
	hits = 0;
	done = false;
	report_due = false;
	wait_hit_max = 0;
	wait_other_max = 0;
	wait_hit_sum = 0;
	isr_limit = (uint32_t)(((uint64_t)CONFIG_FA_RACE_LIMIT_S * 1000000U) /
			       CONFIG_FA_RACE_PERIOD_US);
	isr_report = (uint32_t)(((uint64_t)CONFIG_FA_RACE_REPORT_S * 1000000U) /
				CONFIG_FA_RACE_PERIOD_US);
	start_ms = k_uptime_get();
	running = true;
	fa_tim_periodic((uint32_t)(((uint64_t)CONFIG_FA_RACE_PERIOD_US * fa_tim_hz()) / 1000000U),
			(uint32_t)(((uint64_t)CONFIG_FA_RACE_JITTER_US * fa_tim_hz()) / 1000000U));
}

void fa_race_isr(void)
{
	isr_cyc = fa_cyc();
	if (!running) {
		return;
	}
	isrs++;
	if (isr_report != 0U && (isrs % isr_report) == 0U) {
		report_due = true;
	}
	if (isrs >= isr_limit) {
		done = true;
	}
}

uint32_t fa_race_isrs(void)
{
	return isrs;
}

uint32_t fa_race_isr_cyc(void)
{
	return isr_cyc;
}

void fa_race_loop(void)
{
	loops++;
	if (report_due) {
		report_due = false;
		printk("FA-RACE %s progress elapsed_s=%u isrs=%u loops=%u hits=%u\n", race_id,
		       (uint32_t)((k_uptime_get() - start_ms) / 1000), isrs, loops, hits);
	}
}

void fa_race_hit(void)
{
	hits++;
	if (hits >= CONFIG_FA_RACE_MAX_HITS) {
		done = true;
	}
}

void fa_race_wait(uint32_t wait_cyc, bool hit)
{
	if (hit) {
		wait_hit_max = MAX(wait_hit_max, wait_cyc);
		wait_hit_sum += wait_cyc;
	} else {
		wait_other_max = MAX(wait_other_max, wait_cyc);
	}
}

bool fa_race_done(void)
{
	return done;
}

void fa_race_stop(struct fa_race_stats *st)
{
	fa_tim_stop();
	running = false;
	st->elapsed_ms = (uint32_t)(k_uptime_get() - start_ms);
	st->isrs = isrs;
	st->loops = loops;
	st->hits = hits;
	st->wait_hit_max_cyc = wait_hit_max;
	st->wait_hit_sum_cyc = wait_hit_sum;
	st->wait_other_max_cyc = wait_other_max;
	st->by_hits = (hits >= CONFIG_FA_RACE_MAX_HITS);
}

void fa_race_report(const char *id, const struct fa_race_stats *st)
{
	uint32_t s10 = st->elapsed_ms / 100U; /* tenths of a second */
	uint64_t per_h = (st->elapsed_ms != 0U) ?
				 ((uint64_t)st->hits * 3600000U) / st->elapsed_ms : 0U;
	uint32_t loop_cyc = (st->loops != 0U) ?
				    (uint32_t)(((uint64_t)st->elapsed_ms * (fa_cyc_hz() / 1000U)) /
					       st->loops) : 0U;
	uint32_t wait_hit_mean = (st->hits != 0U) ?
					 (uint32_t)(st->wait_hit_sum_cyc / st->hits) : 0U;

	printk("FINDING %s: RACE hits=%u elapsed_s=%u.%u rate_per_h=%llu isrs=%u loops=%u "
	       "loop_cyc_mean=%u wait_hit_mean_cyc=%u wait_hit_max_cyc=%u "
	       "wait_other_max_cyc=%u stop=%s period_us=%u jitter_us=%u work_cyc=%u "
	       "limit_s=%u max_hits=%u\n",
	       id, st->hits, s10 / 10U, s10 % 10U, (unsigned long long)per_h, st->isrs,
	       st->loops, loop_cyc, wait_hit_mean, st->wait_hit_max_cyc,
	       st->wait_other_max_cyc, st->by_hits ? "hits" : "time", CONFIG_FA_RACE_PERIOD_US,
	       CONFIG_FA_RACE_JITTER_US, CONFIG_FA_RACE_WORK_CYC, CONFIG_FA_RACE_LIMIT_S,
	       CONFIG_FA_RACE_MAX_HITS);
}
