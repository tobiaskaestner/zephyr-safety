# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The design root validation/testing/kernel-tests and its place in the Project."""

from probatrix.benchmarks import cli
from probatrix.benchmarks.studylib import lint
from probatrix.core import config, kinds
from probatrix.core.design import Design
from probatrix.twister import kind

K = kind.KIND
REPO = config.project().repo
ROOT = REPO / "validation" / "testing" / "kernel-tests"


def test_the_design_tree_passes_the_lint_without_a_warning():
    assert [str(p) for p in lint.lint(ROOT)] == []


def test_the_twister_root_resolves_to_the_kind_and_the_latency_root_stays_the_default():
    project = config.project()
    assert project.design_root == REPO / "validation" / "empirical" / "latencies"
    root = project.root_of(ROOT / "st-sem")
    assert root.path == ROOT and root.kind == "twister"
    d = Design(ROOT)
    assert kinds.kind_of(d.top, root) is K
    assert lint.kind_of_root(ROOT) is K and d.prefix == "twister"


def test_design_lint_takes_the_twister_root():
    assert ROOT in cli.lint_roots(None) and cli.lint_roots(ROOT / "st-sem") == [ROOT]


def test_the_design_has_the_study_and_the_two_experiments():
    d = Design(ROOT)
    assert sorted(d.studies) == ["", "sem"] and d.top.data["kind"] == "twister"
    assert sorted(d.experiments) == ["sem-unit", "sem-zephyr"]
    assert {e.study for e in d.experiments.values()} == {"sem"}
    assert [h["id"] for h in d.studies["sem"].hypotheses] == ["H1", "H2"]


def test_the_experiments_read_the_lines_of_the_lists():
    d = Design(ROOT)
    unit, zephyr = (d.experiment(n).data for n in ("sem-unit", "sem-zephyr"))
    pts = K.points(unit)
    assert len(pts) == 12 and {p["axes"]["root"] for p in pts} == {"safety"}
    assert "kernel.unit.sem.real_sched@unit_testing" in [p["id"] for p in pts]
    assert {p["axes"]["root"] for p in K.points(zephyr)} == {"zephyr"}
    assert len(K.generated_checks(unit)) == 12


def test_the_experiments_run_on_the_three_trees_and_the_first_is_the_design_tree():
    d = Design(ROOT)
    for name in ("sem-unit", "sem-zephyr"):
        assert d.experiment(name).data["trees"] == ["zephyr-v4.5.0", "ws-safety-770fdef", "ws-up"]


def test_the_tree_manifest_of_the_release():
    from probatrix.benchmarks import trees
    m = trees.read_manifest(REPO / "validation" / "trees" / "zephyr-v4.5.0.yml")
    z = m["repos"]["zephyr"]
    assert z["url"] == "https://github.com/zephyrproject-rtos/zephyr"
    assert z["rev"] == "41d10b59730406bbab4ca9f1fbbe9e96aafb4966" and list(m["repos"]) == ["zephyr"]
    assert m["zephyr_sdk"] == "1.0.1"
