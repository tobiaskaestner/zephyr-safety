/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

#include <stdarg.h>
#include <stdio.h>

#include <zephyr/kernel.h>
#include <zephyr/sys/printk.h>
#include <cmsis_core.h>

#include <findings/fa.h>

#ifndef FA_GIT_REV
#define FA_GIT_REV "unknown"
#endif

#define FA_EV_SIZE 256

static struct fa_event ev_ring[FA_EV_SIZE];
static uint32_t ev_next;
static bool use_dwt;

static void dwt_start(void)
{
	CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
	DWT->CYCCNT = 0;
	DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;

	/* QEMU has no cycle counter: CYCCNT stays at 0. */
	uint32_t a = DWT->CYCCNT;

	k_busy_wait(10);
	use_dwt = (DWT->CYCCNT != a);
}

uint32_t fa_cyc(void)
{
	return use_dwt ? DWT->CYCCNT : k_cycle_get_32();
}

uint32_t fa_cyc_hz(void)
{
	/* DWT counts the core clock. The core clock is the SysTick clock here. */
	return (uint32_t)sys_clock_hw_cycles_per_sec();
}

uint32_t fa_cyc_to_us(uint32_t cyc)
{
	return (uint32_t)(((uint64_t)cyc * 1000000U) / fa_cyc_hz());
}

uint32_t fa_us_to_cyc(uint32_t us)
{
	return (uint32_t)(((uint64_t)us * fa_cyc_hz()) / 1000000U);
}

uint32_t fa_systick_age(void)
{
	return (SysTick->LOAD - SysTick->VAL) & 0x00ffffffU;
}

const char *fa_state(k_tid_t thread)
{
	static char buf[64];

	return k_thread_state_str(thread, buf, sizeof(buf));
}

void fa_init(const char *id)
{
	dwt_start();
	printk("FINDING-APP %s BEGIN rev=%s board=%s use_switch=%d tickless=%d "
	       "ticks_per_s=%d cpu_hz=%u clock=%s assert=%d waitq=%s "
	       "swap_nonatomic=%d\n",
	       id, FA_GIT_REV, CONFIG_BOARD_TARGET, IS_ENABLED(CONFIG_USE_SWITCH),
	       IS_ENABLED(CONFIG_TICKLESS_KERNEL), CONFIG_SYS_CLOCK_TICKS_PER_SEC,
	       fa_cyc_hz(), use_dwt ? "dwt" : "k_cycle_get_32", IS_ENABLED(CONFIG_ASSERT),
	       IS_ENABLED(CONFIG_WAITQ_SCALABLE) ? "scalable" : "simple",
	       IS_ENABLED(CONFIG_SWAP_NONATOMIC));

	/*
	 * The interrupt lines that are on. Only an enabled interrupt (or
	 * SysTick, which is not an NVIC line) can end a delay that waits for
	 * the next interrupt exit.
	 */
	printk("FINDING-APP %s IRQS enabled=", id);
	bool first = true;

	for (int i = 0; i < CONFIG_NUM_IRQS; i++) {
		if (NVIC_GetEnableIRQ((IRQn_Type)i) != 0U) {
			printk("%s%d", first ? "" : ",", i);
			first = false;
		}
	}
	printk("%s systick=%d\n", first ? "none" : "",
	       (SysTick->CTRL & SysTick_CTRL_TICKINT_Msk) != 0U);
}

void fa_end(const char *id)
{
	printk("FINDING-APP %s END\n", id);
}

void fa_ev_clear(void)
{
	unsigned int key = irq_lock();

	ev_next = 0;
	irq_unlock(key);
}

void fa_ev(uint16_t tag, uint16_t arg)
{
	unsigned int key = irq_lock();
	struct fa_event *e = &ev_ring[ev_next % FA_EV_SIZE];

	e->cyc = fa_cyc();
	e->tag = tag;
	e->arg = arg;
	ev_next++;
	irq_unlock(key);
}

int fa_ev_count(void)
{
	return (ev_next < FA_EV_SIZE) ? (int)ev_next : FA_EV_SIZE;
}

const struct fa_event *fa_ev_get(int i)
{
	if (i < 0 || i >= fa_ev_count()) {
		return NULL;
	}
	/* Index 0 is the oldest event that the ring still holds. */
	uint32_t first = (ev_next < FA_EV_SIZE) ? 0 : ev_next - FA_EV_SIZE;

	return &ev_ring[(first + (uint32_t)i) % FA_EV_SIZE];
}

int fa_ev_index(uint16_t tag)
{
	for (int i = 0; i < fa_ev_count(); i++) {
		if (fa_ev_get(i)->tag == tag) {
			return i;
		}
	}
	return -1;
}

void fa_ev_dump(const char *id, const char *const *names, int n_names)
{
	const struct fa_event *e0 = fa_ev_get(0);

	for (int i = 0; i < fa_ev_count(); i++) {
		const struct fa_event *e = fa_ev_get(i);
		const char *name = (names != NULL && e->tag < n_names) ? names[e->tag] : "?";

		printk("FA-EV %s %d %u %s %u\n", id, i, e->cyc - e0->cyc, name, e->arg);
	}
}

const char *fa_ev_order(const char *const *names, int n_names)
{
	static char buf[200];
	size_t pos = 0;

	buf[0] = '\0';
	for (int i = 0; i < fa_ev_count() && pos < sizeof(buf); i++) {
		const struct fa_event *e = fa_ev_get(i);
		const char *name = (names != NULL && e->tag < n_names) ? names[e->tag] : "?";
		int n = snprintf(&buf[pos], sizeof(buf) - pos, "%s%s:%u", (i == 0) ? "" : ",",
				 name, e->arg);

		if (n < 0) {
			break;
		}
		pos += (size_t)n;
	}
	return buf;
}

static void vline(const char *id, const char *word, const char *fmt, va_list ap)
{
	char buf[256];

	vsnprintf(buf, sizeof(buf), fmt, ap);
	printk("FINDING %s: %s %s\n", id, word, buf);
}

void fa_result(const char *id, bool reproduced, const char *fmt, ...)
{
	va_list ap;

	va_start(ap, fmt);
	vline(id, reproduced ? "REPRODUCED" : "NOT_REPRODUCED", fmt, ap);
	va_end(ap);
}

void fa_info(const char *id, const char *fmt, ...)
{
	va_list ap;

	va_start(ap, fmt);
	vline(id, "INFO", fmt, ap);
	va_end(ap);
}
