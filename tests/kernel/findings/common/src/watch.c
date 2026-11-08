/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

#include <string.h>

#include <zephyr/kernel.h>
#include <zephyr/irq.h>
#include <zephyr/sys/printk.h>
#include <cmsis_core.h>

#include <findings/fa.h>
#include <findings/watch.h>

/* An interrupt "just before the switch": at most this many microseconds. */
#define CAUSE_WINDOW_US 50U

static volatile bool seen;
static volatile uint32_t sw_cyc;
static volatile uint32_t sw_systick_age;
static volatile bool isr_ran;
static volatile uint32_t isr_cyc;

static void spare_isr(const void *arg)
{
	ARG_UNUSED(arg);
	isr_cyc = fa_cyc();
	isr_ran = true;
	/* Nothing else: the ISR wrapper ends with z_arm_int_exit(). */
}

void fa_watch_init(void)
{
	IRQ_CONNECT(FA_SPARE_IRQ, FA_SPARE_PRIO, spare_isr, NULL, 0);
	irq_enable(FA_SPARE_IRQ);
}

void fa_watch_arm(void)
{
	seen = false;
	isr_ran = false;
}

void fa_watch_mark(void)
{
	sw_cyc = fa_cyc();
	sw_systick_age = fa_systick_age();
	seen = true;
}

bool fa_watch_seen(void)
{
	return seen;
}

void fa_watch_spin(enum fa_end_mode mode, uint32_t op_end, struct fa_trial *t)
{
	const uint32_t limit = fa_us_to_cyc(CONFIG_FA_WATCH_LIMIT_MS * 1000U);
	const uint32_t after = fa_us_to_cyc(CONFIG_FA_SPARE_AFTER_US);
	const uint32_t window = fa_us_to_cyc(CAUSE_WINDOW_US);
	bool pended = false;

	while (!seen) {
		uint32_t now = fa_cyc();

		if (now - op_end >= limit) {
			break;
		}
		if (mode == FA_END_SPARE_IRQ && !pended && now - op_end >= after) {
			pended = true;
			NVIC_SetPendingIRQ(FA_SPARE_IRQ);
		}
	}

	t->mode = mode;
	t->systick_age = UINT32_MAX;
	t->spare_age = UINT32_MAX;
	t->delay_cyc = 0;

	if (!seen) {
		t->cause = FA_CAUSE_NONE;
		t->delay_cyc = limit;
		return;
	}
	if ((int32_t)(sw_cyc - op_end) < 0) {
		t->cause = FA_CAUSE_IN_CALL;
		return;
	}

	t->delay_cyc = sw_cyc - op_end;
	t->systick_age = sw_systick_age;
	if (isr_ran && (int32_t)(sw_cyc - isr_cyc) >= 0) {
		t->spare_age = sw_cyc - isr_cyc;
	}

	if (t->spare_age <= window && t->spare_age <= t->systick_age) {
		t->cause = FA_CAUSE_SPARE_IRQ;
	} else if (t->systick_age <= window) {
		t->cause = FA_CAUSE_SYSTICK;
	} else {
		t->cause = FA_CAUSE_OTHER;
	}
}

void fa_trial_add(struct fa_trial_stats *s, const struct fa_trial *t)
{
	if (s->n == 0U) {
		s->min_cyc = UINT32_MAX;
	}
	s->n++;
	s->cause_n[t->cause]++;
	if (t->cause == FA_CAUSE_IN_CALL) {
		return;
	}
	s->delayed++;
	if (t->cause == FA_CAUSE_NONE) {
		return;
	}
	s->switched++;
	s->sum_cyc += t->delay_cyc;
	s->min_cyc = MIN(s->min_cyc, t->delay_cyc);
	s->max_cyc = MAX(s->max_cyc, t->delay_cyc);
}

const char *fa_mode_name(enum fa_end_mode mode)
{
	return (mode == FA_END_NATURAL) ? "natural" : "spare_irq";
}

const char *fa_cause_name(enum fa_end_cause cause)
{
	static const char *const names[FA_CAUSES] = {
		"in_call", "systick", "spare_irq", "other", "none",
	};

	return (cause < FA_CAUSES) ? names[cause] : "?";
}

void fa_trial_print(const char *id, const char *test, int i, const struct fa_trial *t)
{
	printk("FA-TRIAL %s %s mode=%s i=%d end=%s delay_cyc=%u delay_us=%u "
	       "systick_age_cyc=%u spare_age_cyc=%d\n",
	       id, test, fa_mode_name(t->mode), i, fa_cause_name(t->cause), t->delay_cyc,
	       fa_cyc_to_us(t->delay_cyc), t->systick_age,
	       (t->spare_age == UINT32_MAX) ? -1 : (int)t->spare_age);
}

void fa_trial_result(const char *id, const char *test, enum fa_end_mode mode,
		     const struct fa_trial_stats *s, bool reproduced)
{
	uint32_t mean = (s->switched != 0U) ? (uint32_t)(s->sum_cyc / s->switched) : 0U;
	uint32_t min = (s->switched != 0U) ? s->min_cyc : 0U;

	fa_result(id, reproduced,
		  "test=%s mode=%s trials=%u delayed=%u in_call=%u end_systick=%u "
		  "end_spare_irq=%u end_other=%u end_none=%u delay_cycles_min=%u "
		  "delay_cycles_mean=%u delay_cycles_max=%u delay_us_max=%u limit_ms=%u",
		  test, fa_mode_name(mode), s->n, s->delayed, s->cause_n[FA_CAUSE_IN_CALL],
		  s->cause_n[FA_CAUSE_SYSTICK], s->cause_n[FA_CAUSE_SPARE_IRQ],
		  s->cause_n[FA_CAUSE_OTHER], s->cause_n[FA_CAUSE_NONE], min, mean, s->max_cyc,
		  fa_cyc_to_us(s->max_cyc), CONFIG_FA_WATCH_LIMIT_MS);
}

void fa_run_trials(const char *id, const char *test, int op, fa_trial_fn fn,
		   struct fa_trial_stats stats[FA_END_MODES])
{
	memset(stats, 0, sizeof(stats[0]) * FA_END_MODES);
	for (int m = 0; m < FA_END_MODES; m++) {
		for (int i = 0; i < CONFIG_FA_TRIALS; i++) {
			struct fa_trial t;

			fn(op, (enum fa_end_mode)m, &t);
			fa_trial_print(id, test, i, &t);
			fa_trial_add(&stats[m], &t);
		}
	}
}
