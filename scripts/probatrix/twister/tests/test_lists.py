# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The list parser (lists.py) and its agreement with the testcase.yaml of the unit tests."""

import pytest
import yaml

from probatrix.core import config
from probatrix.twister import lists

REPO = config.project().repo
LISTS = REPO / "validation" / "testing" / "kernel-tests" / "st-sem"


def test_a_line():
    got = lists.parse_tests("# c\n\nsafety tests/kernel/unit/sem kernel.unit.sem.poll unit_testing allow=skipped\n"
                            "zephyr tests/kernel/semaphore/semaphore kernel.semaphore native_sim\n")
    assert [t.id for t in got] == ["kernel.unit.sem.poll@unit_testing", "kernel.semaphore@native_sim"]
    assert got[0].allow == ("skipped",) and got[1].allow == ()
    assert got[0].axes == {"root": "safety", "path": "tests/kernel/unit/sem", "scenario": "kernel.unit.sem.poll",
                           "platform": "unit_testing"}
    assert got[1].lineno == 4 and got[1].root == "zephyr"


def test_allow_is_sorted_and_takes_both_statuses():
    (t,) = lists.parse_tests("safety a/b s p allow=skipped,filtered\n")
    assert t.allow == ("filtered", "skipped")


@pytest.mark.parametrize("text, what", [
    ("safety a/b s\n", "3 fields"),
    ("safety a/b s p allow=skipped x\n", "6 fields"),
    ("other a/b s p\n", "root 'other'"),
    ("safety /abs s p\n", "path '/abs'"),
    ("safety a/../b s p\n", "path 'a/../b'"),
    ("safety a/b s%x p\n", "scenario 's%x'"),
    ("safety a/b s native_sim/native\n", "platform 'native_sim/native'"),
    ("safety a/b s p skip=yes\n", "not allow="),
    ("safety a/b s p allow=\n", "not allow="),
    ("safety a/b s p allow=failed\n", "not skipped or filtered"),
    ("safety a/b s p allow=skipped,skipped\n", "each once"),
    ("safety a/b s p\nzephyr c/d s p\n", "is also on line 1"),
    ("safety a/b s p", "no newline"),
])
def test_a_bad_list(text, what):
    with pytest.raises(lists.ListError, match=what):
        lists.parse_tests(text, "t.txt")


def test_the_error_names_the_file_and_the_line():
    with pytest.raises(lists.ListError, match=r"t\.txt:2: root 'x'"):
        lists.parse_tests("safety a s p\nx a s p\n", "t.txt")


def test_the_same_scenario_on_two_platforms_is_two_points():
    got = lists.parse_tests("zephyr a s native_sim\nzephyr a s qemu_x86\n")
    assert [t.id for t in got] == ["s@native_sim", "s@qemu_x86"]


def test_the_groups_have_one_run_for_each_root():
    got = lists.parse_tests("zephyr a s1 p\nsafety b s2 p\nzephyr a s3 p\n")
    g = lists.groups(got)
    assert list(g) == ["safety", "zephyr"] and [t.scenario for t in g["zephyr"]] == ["s1", "s3"]
    assert lists.groups([]) == {}


def test_the_unit_list_has_each_scenario_of_the_testcase_yaml_once():
    tests = yaml.safe_load((REPO / "tests/kernel/unit/sem/testcase.yaml").read_text())["tests"]
    # the CBMC scenarios are build only: the cbmc kind runs them (validation/formal/kernel-cbmc)
    scenarios = [n for n, t in tests.items() if not t.get("build_only")]
    got = lists.read_tests(LISTS / "ex-sem-unit" / "tests.txt")
    assert [t.scenario for t in got] == scenarios
    assert {(t.root, t.path, t.platform) for t in got} == {("safety", "tests/kernel/unit/sem", "unit_testing")}


def test_the_zephyr_list_reads():
    got = lists.read_tests(LISTS / "ex-sem-zephyr" / "tests.txt")
    assert got and {t.root for t in got} == {"zephyr"}
