/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

#include <zephyr/ztest.h>
#include <zephyr/sys/zassert.h>
#include <fakes/assert.h>

DEFINE_FAKE_VOID_FUNC_VARARG(assert_print, const char *, ...);
#ifdef CONFIG_ASSERT_NO_FILE_INFO
DEFINE_FAKE_VOID_FUNC(assert_post_action);
#else
DEFINE_FAKE_VOID_FUNC(assert_post_action, const char *, unsigned int);
#endif

/*
 * Since Zephyr v4.5.0, __ASSERT() ends in the weak hook zassert_post_action().
 * This strong definition forwards to the fake assert_post_action(), so the
 * tests keep the one fake and its call count. The fake returns, so the unit
 * continues after a failed assertion (CONFIG_ASSERT_TEST). The text of the
 * failure goes nowhere: this definition replaces the printer.
 */
void zassert_vprint(const char *fmt, va_list ap)
{
	ARG_UNUSED(fmt);
	ARG_UNUSED(ap);
}

#ifndef CONFIG_ASSERT_TEST
FUNC_NORETURN
#endif
void zassert_post_action(const char *file, unsigned int line)
{
#ifdef CONFIG_ASSERT_NO_FILE_INFO
	ARG_UNUSED(file);
	ARG_UNUSED(line);
	assert_post_action();
#else
	assert_post_action(file, line);
#endif
#ifndef CONFIG_ASSERT_TEST
	CODE_UNREACHABLE;
#endif
}

static void assert_fakes_reset(const struct ztest_unit_test *test, void *fixture)
{
	ARG_UNUSED(test);
	ARG_UNUSED(fixture);

	ASSERT_FFF_FAKES_LIST(RESET_FAKE);
}

ZTEST_RULE(assert_fakes_reset, assert_fakes_reset, NULL);
