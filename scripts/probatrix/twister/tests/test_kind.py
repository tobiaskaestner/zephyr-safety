# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The kind twister: registration, schemas, points, generated checks, the value provider, the dirt paths and lint."""

import pytest
import yaml

from probatrix.core import checks, config, kinds, schema
from probatrix.core.errors import NoValue
from probatrix.twister import kind

K = kind.KIND
LIST = """# c
safety t/unit s1 unit_testing allow=skipped
zephyr tests/kernel/semaphore/semaphore kernel.semaphore native_sim
"""


def experiment(**kw):
    return {"name": "e", "list": "t/tests.txt", "subject": ["t"], "tools": ["t"], "trees": ["ws-up"], **kw}


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "t/unit").mkdir(parents=True)
    (tmp_path / "t/tests.txt").write_text(LIST)
    with config.use(config.Project.at(tmp_path)):
        yield tmp_path


def test_the_kind_is_registered_by_name():
    assert kinds.get("twister") is K
    assert kinds.PLUGINS["twister"] == "probatrix.twister.kind" and "twister" in kinds.names()
    assert (K.schema_prefix, K.format_prefix, K.ref_prefix) == ("twister", "twister", "refs/twister")
    assert K.format_id("app-twister", 1) == "twister-app-twister/1" and K.ref("run", "x", "y") == "refs/twister/run/x/y"
    assert K.instance_axis is None and "twister" in schema.prefixes()
    kinds.get("latbench")
    assert schema.validator("study").schema["$id"] == "latbench/study.schema.yaml"      # the default prefix stays latbench
    assert K.dirt_paths == ("tests/kernel/unit",)


def test_the_schemas_of_the_kind_have_the_id_prefix():
    for f in K.schema_folder.glob("*.schema.yaml"):
        assert yaml.safe_load(f.read_text())["$id"] == f"twister/{f.name}"
    assert len(list(K.schema_folder.glob("*.schema.yaml"))) == 4


def problems(name, data):
    return schema.problems(name, data, "twister")


def test_the_experiment_schema():
    assert problems("experiment", experiment()) == []
    assert problems("experiment", experiment(kind="twister", renamed_from=["old"], trees=["zephyr-v4.5.0", "ws-up"],
                                             acceptance=[{"id": "a", "metric": "evidence",
                                                          "expect": {"equals": True}}])) == []
    assert "missing key" in problems("experiment", {"name": "e"})[0]
    assert "unknown key 'mode'" in problems("experiment", experiment(mode="step"))[0]
    assert problems("experiment", experiment(trees=[]))
    assert problems("experiment", experiment(trees=["a", "a"]))
    assert problems("experiment", experiment(trees=["Bad"]))
    assert problems("experiment", experiment(subject=[]))
    assert problems("experiment", experiment(name="Bad Name"))


def test_the_study_and_hypotheses_schemas():
    assert problems("study", {"name": "s", "kind": "twister", "question": "q", "experiments": ["a"],
                              "substudies": ["b"]}) == []
    assert problems("study", {"name": "s", "board": None})
    assert problems("hypotheses", {"hypotheses": [{"id": "H1", "type": "model", "statement": "s", "checks": [
        {"id": "a", "experiment": "e", "metric": "bad", "expect": {"equals": 0}}]}]}) == []
    assert problems("hypotheses", {"hypotheses": [{"id": "H1"}]})


def test_the_points(repo):
    pts = K.points(experiment())
    assert [p["id"] for p in pts] == ["s1@unit_testing", "kernel.semaphore@native_sim"]
    assert pts[0]["allow"] == ["skipped"] and pts[1]["allow"] == []
    assert pts[1]["axes"] == {"root": "zephyr", "path": "tests/kernel/semaphore/semaphore",
                              "scenario": "kernel.semaphore", "platform": "native_sim"}


def test_a_bad_list_is_a_system_exit_with_the_error(repo):
    (repo / "t/tests.txt").write_text("safety a s p\nsafety a s p\n")
    with pytest.raises(SystemExit, match="also on line 1"):
        K.points(experiment())
    with pytest.raises(SystemExit, match="no such file|No such file"):
        K.points(experiment(list="t/none.txt"))
    with pytest.raises(SystemExit, match="no key list"):
        K.points({"name": "e"})
    assert K.generated_checks(experiment()) == []                      # the generator returns no checks, never raises


def test_the_generated_check_of_each_line_is_bad_equals_zero(repo):
    got = K.generated_checks(experiment())
    assert [c["id"] for c in got] == ["s1@unit_testing-passed", "kernel.semaphore@native_sim-passed"]
    assert got[1] == {"id": "kernel.semaphore@native_sim-passed", "metric": "bad",
                      "select": {"point": "kernel.semaphore@native_sim"}, "expect": {"equals": 0}}
    for c in got:
        assert checks.problems(c, K) == []


def test_the_value_provider():
    rep = {"values": {"status": "passed", "bad": 0, "evidence": True}}
    assert K.value(rep, "status", None) == "passed" and K.value(rep, "evidence", None) is True
    with pytest.raises(NoValue, match="no value 'cases'"):
        K.value(rep, "cases", None)
    with pytest.raises(NoValue, match="no stats"):
        K.value(rep, "bad", "p99")
    assert K.known("bad", None) and K.known("bad_cases", None)
    assert not K.known("bad", "max") and not K.known("latency", None)
    assert K.stat_needed("bad") is False


# ------------------------------------------------------------ lint of an experiment
class E:
    """What lint_experiment reads of a core.design.Experiment."""

    def __init__(self, folder, data, acceptance=()):
        self.folder, self.data, self.name, self.acceptance = folder, data, data["name"], list(acceptance)


def lint_experiment(tmp_path, exp, acceptance=()):
    folder = tmp_path / "ex-e"
    folder.mkdir(exist_ok=True)
    (folder / "experiment.md").write_text("x")
    return K.lint_experiment(E(folder, exp, acceptance))[1]


def texts(found):
    return [t for _, _, t in found]


def test_the_lint_of_a_good_experiment(repo, tmp_path):
    assert lint_experiment(tmp_path, experiment()) == []


def test_the_lint_rules_between_the_keys(repo, tmp_path):
    found = texts(lint_experiment(tmp_path, experiment(subject=["u"], tools=["u"])))
    assert any("the list t/tests.txt is not inside a path of subject" in t for t in found)
    assert any("subject: u does not exist" in t for t in found)
    assert any("tools: u does not exist" in t for t in found)
    found = texts(lint_experiment(tmp_path, experiment(trees=["no-such-tree"])))
    assert found == ["trees: no-such-tree has no tree file validation/trees/no-such-tree.yml"]
    found = texts(lint_experiment(tmp_path, experiment(), [{"id": "a", "metric": "latency", "stat": "p99",
                                                             "expect": {"range": [0, 1]}}]))
    assert any("acceptance a" in t for t in found)


def test_a_test_folder_of_the_safety_repo_must_exist_and_be_in_the_subject(repo, tmp_path):
    (repo / "t/tests.txt").write_text("safety t/missing s p\nsafety u/x s2 p\n")
    (repo / "u/x").mkdir(parents=True)
    found = texts(lint_experiment(tmp_path, experiment()))
    assert found == ["s@p: the test folder t/missing is not in the safety repo",
                     "s2@p: the test folder u/x is not inside a path of subject"]


def test_the_folder_name_and_the_description_are_linted_too(repo, tmp_path):
    folder = tmp_path / "wrong"
    folder.mkdir()
    found = texts(K.lint_experiment(E(folder, experiment()))[1])
    assert any("the folder must be ex-e" in t for t in found) and any("experiment.md" in t for t in found)
