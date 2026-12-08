# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The kind cbmc: registration, schemas, points, generated checks, the value provider, the dirt paths, lint,
and the design root validation/formal/kernel-cbmc."""

import yaml
import pytest

from probatrix.cbmc import kind
from probatrix.core import checks, config, kinds, schema
from probatrix.core.errors import NoValue

K = kind.KIND
REPO = config.project().repo
ROOT = REPO / "validation" / "formal" / "kernel-cbmc"
CONFIGS = """# c
give poll lp64 rtc -
give poll lp64 nortc z_impl_k_sem_give.overflow.1
take poll ilp32 rtc -
"""
PROBES = """give poll lp64 rtc Reach: a
give poll lp64 nortc Reach: a
give poll lp64 nortc Reach: b, c
take poll ilp32 rtc Reach: d
"""
MUTANTS = f"m_a give {'a' * 40} killed\nm_b take {'a' * 40} survived\n"


def experiment(**kw):
    return {"name": "e", "mode": "step", "list": "t/configs.txt", "subject": ["t"], "tools": ["t"],
            "trees": ["ws-up"], **kw}


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "t").mkdir()
    (tmp_path / "t/configs.txt").write_text(CONFIGS)
    (tmp_path / "t/reach.txt").write_text(PROBES)
    (tmp_path / "t/mutants.txt").write_text(MUTANTS)
    with config.use(config.Project.at(tmp_path)):
        yield tmp_path


def test_the_kind_is_registered_by_name():
    assert kinds.get("cbmc") is K
    assert kinds.PLUGINS["cbmc"] == "probatrix.cbmc.kind" and "cbmc" in kinds.names()
    assert (K.schema_prefix, K.format_prefix, K.ref_prefix) == ("cbmc", "cbmc", "refs/cbmc")
    assert K.format_id("app-cbmc", 1) == "cbmc-app-cbmc/1" and K.ref("run", "x", "y") == "refs/cbmc/run/x/y"
    assert K.instance_axis is None and "cbmc" in schema.prefixes()
    kinds.get("latbench")
    assert schema.validator("study").schema["$id"] == "latbench/study.schema.yaml"      # the default prefix stays latbench
    assert K.dirt_paths == ("tests/kernel/unit",)


def test_the_schemas_of_the_kind_have_the_id_prefix():
    for f in K.schema_folder.glob("*.schema.yaml"):
        assert yaml.safe_load(f.read_text())["$id"] == f"cbmc/{f.name}"
    assert len(list(K.schema_folder.glob("*.schema.yaml"))) == 4


def problems(name, data):
    return schema.problems(name, data, "cbmc")


def test_the_experiment_schema():
    assert problems("experiment", experiment()) == []
    assert problems("experiment", experiment(mode="reach", probes="t/reach.txt", kind="cbmc", renamed_from=["old"],
                                             acceptance=[{"id": "a", "metric": "evidence", "expect": {"equals": True}}])) == []
    assert "mode" in problems("experiment", experiment(mode="tlc"))[0]
    assert "missing key" in problems("experiment", {"name": "e", "mode": "step"})[0]
    assert "unknown key 'tool'" in problems("experiment", experiment(tool="cbmc"))[0]
    assert problems("experiment", experiment(trees=[]))
    assert problems("experiment", experiment(trees=["a", "a"]))
    assert problems("experiment", experiment(subject=[]))
    assert problems("experiment", experiment(name="Bad Name"))


def test_the_study_and_hypotheses_schemas():
    assert problems("study", {"name": "s", "kind": "cbmc", "question": "q", "experiments": ["a"],
                              "substudies": ["b"]}) == []
    assert problems("study", {"name": "s", "board": None})
    assert problems("hypotheses", {"hypotheses": [{"id": "H1", "type": "model", "statement": "s", "checks": [
        {"id": "a", "experiment": "e", "metric": "verdict", "expect": {"equals": "pass"}}]}]}) == []
    assert problems("hypotheses", {"hypotheses": [{"id": "H1"}]})


def test_the_points_of_a_step_experiment(repo):
    pts = K.points(experiment())
    assert [p["id"] for p in pts] == ["give-poll-lp64-rtc", "give-poll-lp64-nortc", "take-poll-ilp32-rtc"]
    assert pts[1]["expected"] == "z_impl_k_sem_give.overflow.1" and pts[1]["failed"] == ["z_impl_k_sem_give.overflow.1"]
    assert pts[1]["axes"] == {"fn": "give", "poll": "poll", "model": "lp64", "rtc": "nortc"} and "probes" not in pts[1]


def test_the_points_of_a_reach_experiment_have_their_probes(repo):
    pts = K.points(experiment(mode="reach", probes="t/reach.txt"))
    assert pts[1]["probes"] == ["Reach: a", "Reach: b, c"] and pts[2]["probes"] == ["Reach: d"]


def test_the_points_of_a_mutant_experiment(repo):
    pts = K.points(experiment(mode="mutants", list="t/mutants.txt"))
    assert [(p["id"], p["axes"], p["expected"]) for p in pts] == [("m_a", {"fn": "give"}, "killed"),
                                                                  ("m_b", {"fn": "take"}, "survived")]


def test_a_bad_list_is_a_system_exit_with_the_error(repo):
    (repo / "t/configs.txt").write_text("give poll lp64 rtc -\ngive poll lp64 rtc -\n")
    with pytest.raises(SystemExit, match="also on line 1"):
        K.points(experiment())
    with pytest.raises(SystemExit, match="no such file|No such file"):
        K.points(experiment(list="t/none.txt"))
    (repo / "t/configs.txt").write_text(CONFIGS)
    with pytest.raises(SystemExit, match="no key probes"):
        K.points(experiment(mode="reach"))
    (repo / "t/configs.txt").write_text("bad\n")
    assert K.generated_checks(experiment()) == []                      # the generator returns no checks, never raises


def test_the_probes_must_cover_the_list(repo):
    (repo / "t/reach.txt").write_text("give poll lp64 rtc Reach: a\n")
    with pytest.raises(SystemExit, match="no probe for the configuration give-poll-lp64-nortc"):
        K.points(experiment(mode="reach", probes="t/reach.txt"))


def test_the_generated_checks_of_a_step_experiment(repo):
    got = K.generated_checks(experiment())
    assert [c["id"] for c in got] == ["give-poll-lp64-rtc-verdict", "give-poll-lp64-rtc-failed",
                                      "give-poll-lp64-nortc-verdict", "give-poll-lp64-nortc-failed",
                                      "take-poll-ilp32-rtc-verdict", "take-poll-ilp32-rtc-failed"]
    by = {c["id"]: c for c in got}
    assert by["give-poll-lp64-rtc-verdict"]["expect"] == {"equals": "pass"}
    assert by["give-poll-lp64-nortc-verdict"]["expect"] == {"equals": "fail"}
    assert by["give-poll-lp64-nortc-failed"]["expect"] == {"equals": "z_impl_k_sem_give.overflow.1"}
    assert by["give-poll-lp64-rtc-failed"]["expect"] == {"equals": "-"}
    assert by["take-poll-ilp32-rtc-failed"]["select"] == {"point": "take-poll-ilp32-rtc"}
    for c in got:
        assert checks.problems(c, K) == []


def test_the_generated_checks_of_reach_and_mutants(repo):
    got = {c["id"]: c for c in K.generated_checks(experiment(mode="reach", probes="t/reach.txt"))}
    assert got["give-poll-lp64-nortc-probes-reached"]["expect"] == {"equals": 2}
    assert got["give-poll-lp64-nortc-probes-missing"]["expect"] == {"equals": 0}
    assert got["give-poll-lp64-nortc-probes-extra"]["metric"] == "probes_extra" and len(got) == 15
    got = K.generated_checks(experiment(mode="mutants", list="t/mutants.txt"))
    assert [(c["id"], c["expect"]) for c in got] == [("m_a-verdict", {"equals": "killed"}),
                                                      ("m_b-verdict", {"equals": "survived"})]


def test_the_value_provider():
    rep = {"values": {"verdict": "pass", "exit": 0, "evidence": True}}
    assert K.value(rep, "verdict", None) == "pass" and K.value(rep, "evidence", None) is True
    with pytest.raises(NoValue, match="no value 'failed'"):
        K.value(rep, "failed", None)
    with pytest.raises(NoValue, match="no stats"):
        K.value(rep, "exit", "p99")
    assert K.known("verdict", None) and K.known("probes_missing", None)
    assert not K.known("verdict", "max") and not K.known("latency", None)
    assert K.stat_needed("verdict") is False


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
    assert lint_experiment(tmp_path, experiment(mode="reach", probes="t/reach.txt")) == []


def test_the_lint_rules_between_the_keys(repo, tmp_path):
    assert any("needs probes" in t for t in texts(lint_experiment(tmp_path, experiment(mode="reach"))))
    assert any("probes is for the mode reach" in t for t in texts(lint_experiment(tmp_path, experiment(probes="t/reach.txt"))))
    found = texts(lint_experiment(tmp_path, experiment(subject=["u"], tools=["u"])))
    assert any("the list t/configs.txt is not inside a path of subject" in t for t in found)
    assert any("subject: u does not exist" in t for t in found)
    assert any("tools: u does not exist" in t for t in found)
    found = texts(lint_experiment(tmp_path, experiment(trees=["no-such-tree"])))
    assert found == ["trees: no-such-tree has no tree file validation/trees/no-such-tree.yml"]
    found = texts(lint_experiment(tmp_path, experiment(), [{"id": "a", "metric": "latency", "stat": "p99",
                                                             "expect": {"range": [0, 1]}}]))
    assert any("acceptance a" in t for t in found)


def test_the_folder_name_and_the_description_are_linted_too(repo, tmp_path):
    folder = tmp_path / "wrong"
    folder.mkdir()
    found = texts(K.lint_experiment(E(folder, experiment()))[1])
    assert any("the folder must be ex-e" in t for t in found) and any("experiment.md" in t for t in found)
