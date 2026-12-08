/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * Timer port of the race harness for STM32G4 (NUCLEO-G474RE): TIM5, a
 * 32-bit timer at the core clock, compare channel 1. The board does not use
 * TIM5 (timers5 is disabled in the board devicetree), so no driver touches
 * it. The ISR is a regular ISR (IRQ_CONNECT), like the ISR of a driver.
 */

#include <zephyr/kernel.h>
#include <zephyr/devicetree.h>
#include <zephyr/irq.h>
#include <soc.h>
#include <stm32_ll_bus.h>

#include <findings/race.h>

#define RCC_NODE DT_NODELABEL(rcc)
#define TIM_NODE DT_NODELABEL(timers5)

/* TIM5 is on APB1. With the APB1 prescaler 1, it runs at the core clock. */
BUILD_ASSERT(DT_PROP(RCC_NODE, ahb_prescaler) == 1 && DT_PROP(RCC_NODE, apb1_prescaler) == 1,
	     "TIM5 must run at the core clock");
BUILD_ASSERT(!DT_NODE_HAS_STATUS(TIM_NODE, okay), "a driver uses TIM5");

#define TIM_IRQ  TIM5_IRQn
#define TIM_PRIO 2 /* the same as the spare interrupt: below the IRQ lock */

static fa_tim_fn user_fn;
static volatile bool periodic;
static uint32_t period, jitter;
static uint32_t rng = 0x12345678U;

/* xorshift32: a fast, fixed sequence of numbers for the jitter. */
static uint32_t next_rand(void)
{
	rng ^= rng << 13;
	rng ^= rng >> 17;
	rng ^= rng << 5;
	return rng;
}

static uint32_t next_period(void)
{
	if (jitter == 0U) {
		return period;
	}
	/* Uniform in [period - jitter, period + jitter]. */
	return period - jitter + (next_rand() % (2U * jitter + 1U));
}

static void tim_isr(const void *arg)
{
	ARG_UNUSED(arg);

	if ((TIM5->SR & TIM_SR_CC1IF) == 0U) {
		return;
	}
	TIM5->SR = ~TIM_SR_CC1IF;
	if (periodic) {
		TIM5->CCR1 += next_period();
	} else {
		TIM5->DIER &= ~TIM_DIER_CC1IE;
	}
	if (user_fn != NULL) {
		user_fn();
	}
}

int fa_tim_init(fa_tim_fn fn)
{
	user_fn = fn;
	LL_APB1_GRP1_EnableClock(LL_APB1_GRP1_PERIPH_TIM5);

	TIM5->CR1 = 0;
	TIM5->DIER = 0;
	TIM5->PSC = 0;
	TIM5->ARR = UINT32_MAX;
	TIM5->CCMR1 = 0; /* channel 1: frozen output compare, no pin */
	TIM5->EGR = TIM_EGR_UG;
	TIM5->SR = 0;
	TIM5->CR1 = TIM_CR1_CEN;

	IRQ_CONNECT(TIM5_IRQn, TIM_PRIO, tim_isr, NULL, 0);
	irq_enable(TIM_IRQ);
	return 0;
}

uint32_t fa_tim_now(void)
{
	return TIM5->CNT;
}

uint32_t fa_tim_hz(void)
{
	return (uint32_t)sys_clock_hw_cycles_per_sec();
}

void fa_tim_once(uint32_t at)
{
	periodic = false;
	TIM5->CCR1 = at;
	TIM5->SR = ~TIM_SR_CC1IF;
	TIM5->DIER |= TIM_DIER_CC1IE;
	/* The compare matches only at CNT == CCR1. If CNT has passed it, set
	 * the flag by software, so the call comes at once and not after a wrap
	 * of the counter (25 s).
	 */
	if ((int32_t)(TIM5->CNT - at) >= 0) {
		TIM5->EGR = TIM_EGR_CC1G;
	}
}

void fa_tim_periodic(uint32_t period_cyc, uint32_t jitter_cyc)
{
	period = period_cyc;
	jitter = MIN(jitter_cyc, period_cyc / 2U);
	periodic = true;
	TIM5->CCR1 = TIM5->CNT + next_period();
	TIM5->SR = ~TIM_SR_CC1IF;
	TIM5->DIER |= TIM_DIER_CC1IE;
}

void fa_tim_stop(void)
{
	TIM5->DIER &= ~TIM_DIER_CC1IE;
	periodic = false;
	TIM5->SR = ~TIM_SR_CC1IF;
	NVIC_ClearPendingIRQ(TIM_IRQ);
}
