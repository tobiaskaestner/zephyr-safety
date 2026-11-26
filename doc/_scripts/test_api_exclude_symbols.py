# Copyright (c) 2026 inovex GmbH
#
# SPDX-License-Identifier: Apache-2.0
"""Tests for api_exclude_symbols.py: python -m pytest doc/_scripts -q"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from api_exclude_symbols import exclude_list, input_headers  # noqa: E402


def test_satisfying_internals_are_not_excluded(tmp_path):
    h = tmp_path / "fatal.h"
    h.write_text(
        "/**\n * @brief Fatal.\n * @satisfies ZEP-SRS-16-1\n */\n"
        "void z_fatal_error(unsigned int reason);\n"
        "void z_other(void);\n#define Z_MACRO 1\nstruct _hidden;\n"
    )
    excluded, kept = exclude_list([h])
    assert kept == ["z_fatal_error"]
    assert "z_fatal_error" not in excluded
    assert {"z_other", "Z_MACRO", "_hidden", "*.__unnamed__"} <= set(excluded)


def test_input_headers(tmp_path):
    d = tmp_path / "Doxyfile.in"
    d.write_text(
        "INPUT                  = @DOXY_SRC_DIR@/mainpage.md \\\n"
        "                         @ZEPHYR_BASE@/include/zephyr/kernel.h \\\n"
        "                         \n# a comment\nINPUT_ENCODING = UTF-8\n"
    )
    assert input_headers(d, "/z") == [Path("/z/include/zephyr/kernel.h")]
