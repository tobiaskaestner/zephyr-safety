# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The flag check of the CBMC harness (tests/kernel/unit/common/check_cbmc_flags.py): the goto-cc compile must
get the flags of the testbinary compile, apart from the harness definitions and the options of one file."""

import importlib.util
import json
import shlex

import pytest

from probatrix.core import config

REPO = config.project().repo
TOOL = REPO / "tests" / "kernel" / "unit" / "common" / "check_cbmc_flags.py"

REFERENCE = ("/usr/bin/gcc -DZTEST_UNITTEST -DK_HEAP_MEM_POOL_SIZE=0 -I/z/include -Wundef -imacros /b/autoconf.h "
             "-Wall -m32 -MD -MT x.o -MF x.o.d -o x.o -c /app/src/test_sem.c")
HARNESS = ["-DZTEST_UNITTEST", "-DK_HEAP_MEM_POOL_SIZE=0", "-DKSEM_RUNTIME_CHECKS=1", '-DSEM_C="/z/sem.c"',
           "-I/z/include", "-Wundef", "-imacros", "/b/autoconf.h", "-Wall", "-m32", "-MD", "-MT", "h.o", "-MF",
           "h.o.d", "-o", "h.o", "-c", "/app/cbmc/ksem_harness.c"]


def load():
    spec = importlib.util.spec_from_file_location("check_cbmc_flags", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def world(tmp_path):
    db = [{"directory": "/b", "file": "/app/src/test_sem.c", "command": REFERENCE},
          {"directory": "/b", "file": "/app/src/other.c", "command": "gcc -DOTHER -c /app/src/other.c"}]
    (tmp_path / "cc.json").write_text(json.dumps(db))
    (tmp_path / "args").mkdir()

    def check(harness, macros=("KSEM_RUNTIME_CHECKS", "SEM_C", "KSEM_REACH")):
        (tmp_path / "args" / "a.args").write_text("\n".join(harness) + "\n")
        return load().main(["--compile-commands", str(tmp_path / "cc.json"), "--reference", "/app/src/test_sem.c",
                            "--args-dir", str(tmp_path / "args"), "--ok", str(tmp_path / "ok"),
                            "--harness-macros", *macros])

    return check, tmp_path


def test_the_flags_of_the_harness_are_the_flags_of_the_testbinary(world):
    check, tmp = world
    assert check(HARNESS) == 0 and "1 harness compiles" in (tmp / "ok").read_text()


def test_a_missing_flag_fails_the_check(world, capsys):
    check, tmp = world
    assert check([a for a in HARNESS if a != "-Wundef"]) == 1
    assert "only in testbinary: ['-Wundef']" in capsys.readouterr().err and not (tmp / "ok").exists()


def test_an_extra_flag_fails_the_check(world, capsys):
    check, _ = world
    assert check([*HARNESS, "-DEXTRA=1"]) == 1
    assert "only in goto-cc: ['-DEXTRA=1']" in capsys.readouterr().err


def test_another_data_model_fails_the_check(world):
    check, _ = world
    assert check(["-m64" if a == "-m32" else a for a in HARNESS]) == 1


def test_a_changed_order_fails_the_check(world, capsys):
    check, _ = world
    h = list(HARNESS)
    h[0], h[1] = h[1], h[0]
    assert check(h) == 1 and "order differs: True" in capsys.readouterr().err


def test_a_harness_definition_is_not_a_difference(world):
    check, _ = world
    assert check([*HARNESS, "-DKSEM_REACH"]) == 0


def test_a_reference_that_is_not_in_the_database_fails(world):
    check, tmp = world
    (tmp / "cc.json").write_text("[]")
    assert check(HARNESS) == 1


def test_the_flags_function_drops_the_options_of_one_file():
    mod = load()
    assert mod.flags(shlex.split(REFERENCE)[1:], "/app/src/test_sem.c", set()) == [
        "-DZTEST_UNITTEST", "-DK_HEAP_MEM_POOL_SIZE=0", "-I/z/include", "-Wundef", "-imacros", "/b/autoconf.h",
        "-Wall", "-m32"]
