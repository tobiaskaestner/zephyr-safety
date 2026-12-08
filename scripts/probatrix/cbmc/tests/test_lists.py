# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The list parser (lists.py), and its agreement with mutants.py and with the scenarios of testcase.yaml."""

import importlib.util
import json
import os
import re
import subprocess
from pathlib import Path

import pytest

from probatrix.cbmc import lists
from probatrix.core import config

REPO = config.project().repo
CBMC = REPO / "tests" / "kernel" / "unit" / "sem" / "cbmc"
COMMIT = "41d10b59730406bbab4ca9f1fbbe9e96aafb4966"


def test_a_configuration_line():
    got = lists.parse_configs("# c\n\ngive poll lp64 rtc -\ngive poll lp64 nortc b.x.2,a.y.1\n")
    assert [c.id for c in got] == ["give-poll-lp64-rtc", "give-poll-lp64-nortc"]
    assert got[0].failed == () and got[0].expected == "-"
    assert got[1].failed == ("a.y.1", "b.x.2") and got[1].expected == "a.y.1,b.x.2"       # sorted
    assert got[1].axes == {"fn": "give", "poll": "poll", "model": "lp64", "rtc": "nortc"}
    assert got[1].lineno == 4 and got[1].key == ("give", "poll", "lp64", "nortc")


@pytest.mark.parametrize("text, what", [
    ("give poll lp64 rtc\n", "4 fields"),
    ("give poll lp64 rtc - x\n", "6 fields"),
    ("pull poll lp64 rtc -\n", "fn 'pull'"),
    ("give none lp64 rtc -\n", "poll 'none'"),
    ("give poll lp32 rtc -\n", "model 'lp32'"),
    ("give poll lp64 maybe -\n", "rtc 'maybe'"),
    ("give poll lp64 rtc a b\n", "6 fields"),
    ("give poll lp64 rtc a,a\n", "each once"),
    ("give poll lp64 rtc a b,\n", "6 fields"),
    ("give poll lp64 rtc a$\n", "failed 'a$'"),
    ("give poll lp64 rtc -\ngive poll lp64 rtc -\n", "also on line 1"),
    ("give poll lp64 rtc -", "no newline"),
])
def test_a_bad_configuration_list(text, what):
    with pytest.raises(lists.ListError, match=re.escape(what)):
        lists.parse_configs(text, "c.txt")


def test_the_error_names_the_file_and_the_line():
    with pytest.raises(lists.ListError, match=r"^c\.txt:2: "):
        lists.parse_configs("# x\nbad\n", "c.txt")


def test_the_mutant_lines():
    got = lists.parse_mutants(f"# c\nm_a give {COMMIT} killed\nm_b take {COMMIT} survived\n")
    assert [(m.name, m.fn, m.expected) for m in got] == [("m_a", "give", "killed"), ("m_b", "take", "survived")]
    assert got[0].commit == COMMIT and got[0].id == "m_a"
    assert lists.parse_mutants(f"m give {COMMIT} not-applicable\n")[0].expected == "not-applicable"


@pytest.mark.parametrize("text, what", [
    (f"m give {COMMIT}\n", "3 fields"),
    (f"M give {COMMIT} killed\n", "the name 'M'"),
    (f"m push {COMMIT} killed\n", "fn 'push'"),
    ("m give 770fdef killed\n", "full commit id"),
    (f"m give {COMMIT} dead\n", "verdict 'dead'"),
    (f"m give {COMMIT} killed\nm take {COMMIT} killed\n", "also on line 1"),
])
def test_a_bad_mutant_list(text, what):
    with pytest.raises(lists.ListError, match=re.escape(what)):
        lists.parse_mutants(text)


def test_the_probe_message_is_the_rest_of_the_line():
    got = lists.parse_probes("give poll lp64 rtc Reach: a, b  # c\ngive poll lp64 rtc Reach: other\n")
    assert got.by_config == {("give", "poll", "lp64", "rtc"): ["Reach: a, b  # c", "Reach: other"]}
    with pytest.raises(lists.ListError, match="listed twice"):
        lists.parse_probes("give poll lp64 rtc Reach: a\ngive poll lp64 rtc Reach: a\n")
    with pytest.raises(lists.ListError, match="5 fields|4 fields"):
        lists.parse_probes("give poll lp64 rtc\n")


def test_the_probes_belong_to_the_configurations():
    configs = lists.parse_configs("give poll lp64 rtc -\ngive poll lp64 nortc -\n")
    ok = lists.parse_probes("give poll lp64 rtc Reach: a\ngive poll lp64 nortc Reach: a\n")
    lists.check_probes(ok, configs)
    with pytest.raises(lists.ListError, match="no probe for the configuration give-poll-lp64-nortc"):
        lists.check_probes(lists.parse_probes("give poll lp64 rtc Reach: a\n"), configs)
    with pytest.raises(lists.ListError, match="take-poll-lp64-rtc, which is not"):
        lists.check_probes(lists.parse_probes("give poll lp64 rtc Reach: a\ngive poll lp64 nortc Reach: a\n"
                                              "take poll lp64 rtc Reach: a\n"), configs)


def test_failed_text():
    assert lists.failed_text([]) == "-" and lists.failed_text({"b", "a"}) == "a,b"


# ------------------------------------------------------------ the real files
def test_the_real_configurations():
    configs = lists.read_configs(CBMC / "configs.txt")
    assert len(configs) == 16 and len({c.id for c in configs}) == 16
    assert sorted(c.id for c in configs if c.failed) == sorted(
        f"give-{p}-{m}-nortc" for m in ("lp64", "ilp32") for p in ("poll", "nopoll"))
    assert {c.failed for c in configs if c.failed} == {("z_impl_k_sem_give.overflow.1",)}


def test_the_real_probes():
    configs = lists.read_configs(CBMC / "configs.txt")
    probes = lists.read_probes(CBMC / "reach.txt")
    lists.check_probes(probes, configs)
    counts = {c.id: len(probes.by_config[c.key]) for c in configs}
    # the README: give 9 (poll, no rtc), 6 (poll, rtc), 8 (nopoll, no rtc), 5 (nopoll, rtc); take 5 each
    assert counts["give-poll-lp64-nortc"] == 9 and counts["give-poll-ilp32-nortc"] == 9
    assert counts["give-poll-lp64-rtc"] == 6 and counts["give-nopoll-lp64-nortc"] == 8
    assert counts["give-nopoll-ilp32-rtc"] == 5
    assert {n for k, n in counts.items() if k.startswith("take-")} == {5}


def test_the_real_mutants():
    mutants = lists.read_mutants(CBMC / "mutants.txt")
    assert len(mutants) == 30
    assert sum(m.fn == "give" for m in mutants) == 20 and sum(m.fn == "take" for m in mutants) == 10
    assert [m.name for m in mutants if m.expected != "killed"] == ["take_isr_assert_removed"]
    assert {m.commit for m in mutants} == {COMMIT}


# ------------------------------------------------------------ mutants.py and the build read the same files
def load_mutants_tool():
    spec = importlib.util.spec_from_file_location("sem_cbmc_mutants", CBMC / "mutants.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_mutants_py_reads_the_lists_of_the_kind():
    tool = load_mutants_tool()
    mine = lists.read_mutants(CBMC / "mutants.txt")
    assert tool.read_mutants() == [(m.name, m.fn, m.commit, m.expected) for m in mine]
    assert set(tool.MUTANTS) == {m.name for m in mine}
    configs = lists.read_configs(CBMC / "configs.txt")
    for fn in ("give", "take"):
        assert tool.read_configs(fn) == [(c.poll, c.model, c.rtc) for c in configs if c.fn == fn]


def test_a_mutant_that_does_not_match_is_not_an_error():
    tool = load_mutants_tool()
    assert tool.apply("int x;\n", tool.MUTANTS["give_cap16"]) is None
    text = "a (sem->count != sem->limit) b\n"
    assert tool.apply(text, [("(sem->count != sem->limit)", "(1)")]) == "a (1) b\n"
    assert tool.apply(text + text, [("(sem->count != sem->limit)", "(1)")]) is None        # twice: not exactly once


# The kernel/sem.c that the patterns match: (the blob, where to find a tree with it).
SEM_C = {
    "832de2fb358b0da20351bbcd70566e992b238cc1": "770fdef1567",
    "906d902897ae0c5824c6553b5b6124359d971187": "v4.5.0",
}


def sem_c_candidates():
    """The sem.c files that exist beside the repo and in the trees root of the default lab."""
    out = [REPO.parent / "zephyr" / "kernel" / "sem.c"]
    root = os.environ.get("LATBENCH_TREES_ROOT")
    if root:
        out += list(Path(root).glob("*/zephyr/kernel/sem.c"))
    return [p for p in out if p.is_file()]


def test_the_patterns_match_the_sem_c_of_the_pinned_commits():
    tool = load_mutants_tool()
    found = 0
    for sem in sem_c_candidates():
        blob = subprocess.run(["git", "hash-object", str(sem)], capture_output=True, text=True).stdout.strip()
        if blob not in SEM_C:
            continue
        found += 1
        text = sem.read_text()
        bad = [n for n, edits in tool.MUTANTS.items() if tool.apply(text, edits) is None]
        assert bad == [], SEM_C[blob]
        assert tool.apply(text, tool.MUTANTS["take_isr_assert_removed"]) != text
    if not found:
        pytest.skip("no zephyr tree with the sem.c of 770fdef1567 or v4.5.0")


def test_the_lock_expression_of_a_sem_c():
    tool = load_mutants_tool()
    assert tool.lock_expression("struct k_spinlock *lock = sem_spinlock_get(sem);\n") == "lock"
    assert tool.lock_expression("k_spin_lock(&sem_lock);\n") == "&sem_lock"
    edits = [("k_spin_unlock(@LOCK@, key);", "k_spin_unlock(@LOCK@, key + 1);")]
    assert tool.apply("k_spin_unlock(&sem_lock, key);", edits) == "k_spin_unlock(&sem_lock, key + 1);"
    assert tool.apply("x = sem_spinlock_get(sem); k_spin_unlock(lock, key);", edits) == \
        "x = sem_spinlock_get(sem); k_spin_unlock(lock, key + 1);"


def test_the_failures_of_a_cbmc_output(tmp_path):
    tool = load_mutants_tool()
    f = tmp_path / "cbmc.json"
    f.write_text(json.dumps([{"program": "CBMC"}, {"result": [
        {"property": "a.assertion.3", "description": "the message", "status": "FAILURE"},
        {"property": "fn.overflow.2", "description": "arithmetic overflow on unsigned + in x + y", "status": "FAILURE"},
        {"property": "fn.overflow.9", "description": "arithmetic overflow on unsigned + in z", "status": "SUCCESS"}]},
        {"cProverStatus": "failure"}]))
    assert tool.failures(f) == {"the message", "fn.overflow: arithmetic overflow on unsigned +"}


def test_the_scenarios_of_the_build_are_the_configurations_of_the_list():
    """Each (poll, model) of configs.txt is a CBMC scenario of testcase.yaml, and the reverse."""
    import yaml
    tests = yaml.safe_load((REPO / "tests/kernel/unit/sem/testcase.yaml").read_text())["tests"]
    scenarios = {n for n in tests if n.startswith("kernel.unit.sem.cbmc.")}
    configs = lists.read_configs(CBMC / "configs.txt")
    assert scenarios == {f"kernel.unit.sem.cbmc.{c.poll}.{c.model}" for c in configs}
    for c in configs:
        t = tests[f"kernel.unit.sem.cbmc.{c.poll}.{c.model}"]
        extra = t["extra_configs"]
        assert ("CONFIG_POLL=y" in extra) == (c.poll == "poll"), c.id
        assert ("CONFIG_KERNEL_UNIT_ILP32=y" in extra) == (c.model == "ilp32"), c.id
        assert "CONFIG_KERNEL_UNIT_CBMC=y" in extra and t["build_only"] is True
        assert ("ilp32" in ([t["tags"]] if isinstance(t["tags"], str) else t["tags"])) == (c.model == "ilp32"), c.id
