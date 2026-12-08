# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The design root validation/formal/kernel-cbmc and its place in the Project."""

from probatrix.benchmarks import cli
from probatrix.benchmarks.studylib import lint
from probatrix.cbmc import kind
from probatrix.core import config, kinds
from probatrix.core.design import Design

K = kind.KIND
REPO = config.project().repo
ROOT = REPO / "validation" / "formal" / "kernel-cbmc"


def test_the_design_tree_passes_the_lint_without_a_warning():
    assert [str(p) for p in lint.lint(ROOT)] == []


def test_the_cbmc_root_resolves_to_the_kind_and_the_latency_root_stays_the_default():
    project = config.project()
    assert project.design_root == REPO / "validation" / "empirical" / "latencies"
    assert project.default_kind == "latbench"
    root = project.root_of(ROOT / "st-sem")
    assert root.path == ROOT and root.kind == "cbmc"
    d = Design(ROOT)
    assert kinds.kind_of(d.top, root) is K
    assert lint.kind_of_root(ROOT) is K and d.prefix == "cbmc"


def test_design_lint_takes_the_cbmc_root():
    roots = cli.lint_roots(None)
    assert roots[0] == REPO / "validation" / "empirical" / "latencies" and ROOT in roots   # and the roots of other kinds
    assert cli.lint_roots(ROOT / "st-sem") == [ROOT]


def test_the_design_has_the_study_and_the_three_experiments():
    d = Design(ROOT)
    assert sorted(d.studies) == ["", "sem"] and d.top.data["kind"] == "cbmc"
    assert sorted(d.experiments) == ["sem-mutants", "sem-reach", "sem-step"]
    assert {e.study for e in d.experiments.values()} == {"sem"}
    assert [h["id"] for h in d.studies["sem"].hypotheses] == ["H1", "H2", "H3"]


def test_the_experiments_read_the_lines_of_the_lists():
    d = Design(ROOT)
    step, reach, mutants = (d.experiment(n).data for n in ("sem-step", "sem-reach", "sem-mutants"))
    pts = K.points(step)
    assert len(pts) == 16 and pts[0]["id"] == "give-poll-lp64-rtc" and pts[-1]["id"] == "take-nopoll-ilp32-nortc"
    assert len(K.points(reach)) == 16 and sum(len(p["probes"]) for p in K.points(reach)) == 96
    assert len(K.points(mutants)) == 30
    assert len(K.generated_checks(step)) == 32 and len(K.generated_checks(mutants)) == 30
    assert len(K.generated_checks(reach)) == 16 * 5
    for e in (step, reach, mutants):
        for p in [*e["subject"], *e["tools"]]:
            assert (REPO / p).exists(), p
        assert e["trees"][0] == "zephyr-v4.5.0"
    assert d.experiment("sem-step").data["trees"] == ["zephyr-v4.5.0", "ws-safety-770fdef", "ws-up"]
    assert d.experiment("sem-reach").data["trees"] == ["zephyr-v4.5.0", "ws-safety-770fdef", "ws-up"]
    assert mutants["trees"] == ["zephyr-v4.5.0", "ws-safety-770fdef", "ws-up"]


def test_the_trees_of_the_experiments_exist():
    from probatrix.benchmarks import trees
    cfg = trees.load(find_lab=False)
    for e in Design(ROOT).experiments.values():
        assert set(e.data["trees"]) <= set(cfg["trees"])
    assert cfg["trees"]["ws-safety-770fdef"]["repos"]["zephyr"]["rev"] == "770fdef15673c1f2d04a27ca0b750f75a6bec3da"
    assert list(cfg["trees"]["ws-safety-770fdef"]["repos"]) == ["zephyr"]


def test_the_subject_of_the_experiments_covers_what_the_build_reads():
    for e in Design(ROOT).experiments.values():
        s = e.data["subject"]
        for need in ("tests/kernel/unit/sem/cbmc/ksem_harness.c",
                     "tests/kernel/unit/sem/cbmc/configs.txt", "tests/kernel/unit/common/include",
                     "cmake/modules/kernel_unit.cmake", "cmake/util/kernel_unit_cbmc_run.cmake",
                     "tests/kernel/unit/common/cbmc_goto_cc.sh", "tests/kernel/unit/common/check_cbmc_flags.py",
                     "tests/kernel/unit/common/Kconfig", "tests/kernel/unit/sem/Kconfig",
                     "tests/kernel/unit/sem/CMakeLists.txt", "tests/kernel/unit/sem/testcase.yaml"):
            assert need in s, (e.name, need)
    assert "tests/kernel/unit/sem/cbmc/mutants.py" in Design(ROOT).experiment("sem-mutants").data["subject"]
    assert "tests/kernel/unit/sem/cbmc/reach.txt" in Design(ROOT).experiment("sem-reach").data["subject"]
    for e in Design(ROOT).experiments.values():
        assert not [p for p in e.data["subject"] if p.endswith(("run.sh", "ilp32-gcc.sh"))], e.name
