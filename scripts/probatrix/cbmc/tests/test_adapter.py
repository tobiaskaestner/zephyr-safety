# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The adapter (adapter.py) over the raw runs in tests/fixtures, and the core build over it.

The fixtures are cut-down copies of real runs of run.py (2026-11-01, Zephyr 770fdef1567, CBMC 6.8.0, aarch64): only
some points, and for each a cbmc.txt (the plain log) with the failed properties, the verdict and the first ten
properties that hold. Each cbmc.json (--json-ui) is made from that cbmc.txt: the same properties, with the
fields property, description and status, and cProverStatus.
"""

import json
import shutil
from pathlib import Path

import pytest
import yaml

from probatrix.cbmc import adapter, lists, review
from probatrix.cbmc import kind as kindmod
from probatrix.core import build, config, seal

K = kindmod.KIND
FIXTURES = Path(__file__).resolve().parent / "fixtures"
UTC = "20261101T111854Z"
MADE_BY = {"tool": "scripts/probatrix/study.py", "safety_rev": "0" * 40}


def copy_run(mode, dst):
    shutil.copytree(FIXTURES / f"run-{mode}", dst)
    return dst


def edit_json(path, **changes):
    d = json.loads(Path(path).read_text())
    for k, v in changes.items():
        if isinstance(v, dict) and isinstance(d.get(k), dict):
            d[k].update(v)
        else:
            d[k] = v
    Path(path).write_text(json.dumps(d))


# ------------------------------------------------------------ cbmc.json
def test_the_outcome_of_a_cbmc_output():
    out = adapter.parse_cbmc((FIXTURES / "run-step" / "points" / "give-poll-lp64-nortc" / "cbmc.json").read_text())
    assert out == {"failed": ["z_impl_k_sem_give.overflow.1"], "probes": [], "success": 10, "done": True}
    out = adapter.parse_cbmc((FIXTURES / "run-step" / "points" / "take-poll-lp64-rtc" / "cbmc.json").read_text())
    assert out["failed"] == [] and out["success"] == 10 and out["done"]


def test_the_probes_are_not_failed_properties():
    out = adapter.parse_cbmc((FIXTURES / "run-reach" / "points" / "give-poll-lp64-nortc" / "cbmc.json").read_text())
    assert out["failed"] == ["z_impl_k_sem_give.overflow.1"]
    assert len(out["probes"]) == 9 and "Reach: limit 0" in out["probes"]


def test_an_output_without_a_result_is_not_done():
    assert adapter.parse_cbmc("goto-cc: error\n")["done"] is False


# ------------------------------------------------------------ values
def values(mode, pid, tmp_path, evidence=True):
    raw = adapter.Raw(copy_run(mode, tmp_path / "r"))
    return adapter.values_of(raw, next(p for p in raw.points if p["id"] == pid), evidence)


def test_values_of_a_step_with_the_expected_failure(tmp_path):
    v = values("step", "give-poll-lp64-nortc", tmp_path)
    assert v["verdict"] == "fail" and v["failed"] == "z_impl_k_sem_give.overflow.1"
    assert v["expected"] == v["failed"] and v["failures"] == 1 and v["properties"] == 10
    assert v["exit"] == 0 and v["seconds"] == pytest.approx(0.4) and v["evidence"] is True
    assert set(v) <= set(kindmod.VALUES)


def test_the_exit_value_is_0_for_exactly_the_expected_failures(tmp_path):
    run = copy_run("step", tmp_path / "r")
    raw = adapter.Raw(run)
    point = next(p for p in raw.points if p["id"] == "give-poll-lp64-rtc")
    res = run / "points" / "give-poll-lp64-rtc" / "result.json"
    edit_json(res, cbmc_exit=0)
    assert adapter.values_of(raw, point, True)["exit"] == 0
    edit_json(res, expected_failed=["z_impl_k_sem_give.overflow.1"])              # the list expects a failure
    assert adapter.values_of(raw, point, True)["exit"] == 1
    edit_json(res, expected_failed=[], cbmc_exit=6)                              # CBMC itself failed
    assert adapter.values_of(raw, point, True)["exit"] == 6


def test_a_run_of_run_sh_has_no_cbmc_json_and_is_still_read(tmp_path):
    """The runs before the twister build have cbmc.txt and the exit value of run.sh in result.json."""
    run = copy_run("step", tmp_path / "r")
    for f in (run / "points").glob("*/cbmc.json"):
        f.unlink()
    raw = adapter.Raw(run)
    got = {p["id"]: adapter.values_of(raw, p, True) for p in raw.points}
    v = got["give-poll-lp64-nortc"]
    assert (v["verdict"], v["failed"], v["properties"], v["exit"]) == ("fail", "z_impl_k_sem_give.overflow.1", 10, 0)
    assert got["take-poll-lp64-rtc"]["verdict"] == "pass"


def test_values_of_a_step_that_passes(tmp_path):
    v = values("step", "take-poll-lp64-rtc", tmp_path, evidence=False)
    assert (v["verdict"], v["failed"], v["expected"], v["failures"], v["evidence"]) == ("pass", "-", "-", 0, False)


def test_values_of_a_reach_point(tmp_path):
    v = values("reach", "give-poll-lp64-nortc", tmp_path)
    assert v["verdict"] == "fail" and v["failed"] == "z_impl_k_sem_give.overflow.1"       # the probes are not in it
    assert (v["probes_expected"], v["probes_reached"], v["probes_missing"], v["probes_extra"]) == (9, 9, 0, 0)
    assert v["missing"] == "-" and v["extra"] == "-" and set(v) <= set(kindmod.VALUES)
    v = values("reach", "take-poll-lp64-rtc", tmp_path / "x")
    assert v["verdict"] == "pass" and v["probes_reached"] == 5 == v["probes_expected"]


def test_a_probe_that_holds_is_missing_and_a_probe_of_another_configuration_is_extra(tmp_path):
    run = copy_run("reach", tmp_path / "r")
    f = run / "points" / "take-poll-lp64-rtc" / "cbmc.json"
    items = json.loads(f.read_text())
    results = next(i for i in items if "result" in i)["result"]
    next(r for r in results if r["description"] == "Reach: take busy")["status"] = "SUCCESS"
    results.append({"property": "harness_take.assertion.99", "description": "Reach: limit 0", "status": "FAILURE"})
    f.write_text(json.dumps(items))
    raw = adapter.Raw(run)
    v = adapter.values_of(raw, next(p for p in raw.points if p["id"] == "take-poll-lp64-rtc"), True)
    assert (v["probes_missing"], v["probes_extra"], v["probes_reached"]) == (1, 1, 5)
    assert v["missing"] == "Reach: take busy" and v["extra"] == "Reach: limit 0"


def test_values_of_mutants(tmp_path):
    v = values("mutants", "give_cap16", tmp_path)
    assert (v["verdict"], v["expected"], v["killed_in"], v["configs"]) == ("killed", "killed", 8, 8)
    v = values("mutants", "take_isr_assert_removed", tmp_path / "a")
    assert (v["verdict"], v["expected"], v["killed_in"]) == ("survived", "survived", 0)
    v = values("mutants", "give_unlock_wrong_key", tmp_path / "b")
    assert (v["verdict"], v["expected"]) == ("not-applicable", "killed") and v["killed_in"] == 0
    assert set(v) <= set(kindmod.VALUES)


def test_a_point_without_output_is_an_error_not_a_pass(tmp_path):
    run = copy_run("step", tmp_path / "r")
    (run / "points" / "take-poll-lp64-rtc" / "cbmc.json").unlink()
    (run / "points" / "take-poll-lp64-rtc" / "cbmc.txt").unlink()
    raw = adapter.Raw(run)
    v = adapter.values_of(raw, next(p for p in raw.points if p["id"] == "take-poll-lp64-rtc"), True)
    assert v["verdict"] == "error" and v["failed"] == "-"
    (run / "points" / "give-poll-lp64-rtc" / "cbmc.json").write_text("goto-cc: error: x\n")
    v = adapter.values_of(raw, next(p for p in raw.points if p["id"] == "give-poll-lp64-rtc"), True)
    assert v["verdict"] == "error"


# ------------------------------------------------------------ the evidence rule and the role
JOB = {"repo": {"rev": "a" * 40, "dirty": False},
       "tree": {"name": "t", "rev": "b" * 40, "pin": "b" * 40, "dirty": False, "local": False}, "status": "complete"}


def job(**changes):
    out = json.loads(json.dumps(JOB))
    for k, v in changes.items():
        out[k].update(v) if isinstance(v, dict) else out.__setitem__(k, v)
    return out


IDS = {p: f"{i:040x}" for i, p in enumerate(review.BOUND)}


def facts(entries, blobs=None):
    return {"review": {"file": review.REVIEW_FILE, "blobs": dict(blobs or IDS), "entries": entries}}


def entry(files=None, **kw):
    return {"reviewer": "Jane Doe", "date": "2026-11-02", "actions": ["KSem!Give"], "files": dict(files or IDS), **kw}


REVIEWED = facts([entry()])


def test_the_evidence_rule_one_reason_at_a_time():
    ev = lambda j, tools=None: adapter.evidence_reasons(j, tools, REVIEWED)   # noqa: E731
    assert ev(job()) == []
    assert ev(job(repo={"dirty": True})) == ["the safety repo was not clean"]
    assert ev(job(repo={"rev": None})) == ["the revision of the safety repo is not known"]
    assert ev(job(tree={"rev": "c" * 40})) == ["the tree was not at its pin"]
    assert ev(job(tree={"dirty": True})) == ["the tree was not clean"]
    assert ev(job(tree={"local": True})) == ["a local tree, not the pinned tree"]
    assert ev(job(status="incomplete")) == ["the run did not complete"]


def test_the_cbmc_version_is_recorded_not_checked():
    assert adapter.evidence_reasons(job(), {"cbmc": "6.11.0"}, REVIEWED) \
        == adapter.evidence_reasons(job(), {"cbmc": None}, REVIEWED) == []
    assert adapter.evidence_reasons(job(), {}, REVIEWED) == []


def test_the_review_no_entry():
    r = adapter.evidence_reasons(job(), None, facts([]))
    assert r == ["the predicate is not reviewed at this version: no review"]
    assert adapter.evidence_reasons(job(), None, facts(None)) == r          # no review file at the revision


def test_the_review_entry_equal():
    assert adapter.evidence_reasons(job(), None, facts([entry()])) == []
    # an older entry for other files and a newer one that is equal: reviewed
    old = entry({**IDS, review.BOUND[0]: "f" * 40})
    assert adapter.evidence_reasons(job(), None, facts([old, entry()])) == []


def test_the_review_one_file_differs():
    changed = {**IDS, "spec/tla/kernel/Scheduler.tla": "e" * 40}
    r = adapter.evidence_reasons(job(), None, facts([entry()], changed))
    assert len(r) == 1 and r[0].startswith("the predicate is not reviewed at this version: differs from the newest")
    assert r[0].endswith("in spec/tla/kernel/Scheduler.tla") and "Jane Doe" in r[0]
    assert review.differing(IDS, changed) == ["spec/tla/kernel/Scheduler.tla"]


def test_a_run_before_the_move_of_the_modules_uses_the_paths_of_its_record():
    old = {p.replace("spec/tla/kernel/KSem", "spec/tla/objects/KSem").replace("spec/tla/kernel/", "spec/tla/lib/"): i
           for p, i in IDS.items()}
    assert "spec/tla/objects/KSem.tla" in old and "spec/tla/lib/Scheduler.tla" in old
    assert adapter.evidence_reasons(job(), None, facts([entry(old)], old)) == []
    changed = {**old, "spec/tla/lib/Scheduler.tla": "e" * 40}
    r = adapter.evidence_reasons(job(), None, facts([entry(old)], changed))
    assert len(r) == 1 and r[0].endswith("in spec/tla/lib/Scheduler.tla")
    # An entry with the new paths does not cover a record with the old paths, with the same ids.
    assert adapter.evidence_reasons(job(), None, facts([entry()], old)) != []


def test_the_review_entry_without_a_person_does_not_count():
    assert adapter.evidence_reasons(job(), None, facts([entry(reviewer="")])) \
        == ["the predicate is not reviewed at this version: no review"]
    e = entry()
    del e["files"]
    assert adapter.evidence_reasons(job(), None, facts([e]))


def test_an_old_run_without_the_review_facts_is_not_evidence():
    for subject in ({}, {"revision": "r" * 40}, None, {"review": {"file": "x"}}):
        r = adapter.evidence_reasons(job(), None, subject)
        assert r == ["the predicate is not reviewed at this version: the run has no record of the review facts "
                     "(a run made before D38)"]


def test_the_fixture_runs_are_evidence_runs(tmp_path):
    for mode in ("step", "reach", "mutants"):
        raw = adapter.Raw(copy_run(mode, tmp_path / mode))
        assert adapter.evidence_of(raw) == (True, [])


def rec(tree, tools):
    return {"revision": "r" * 40, "subject_tree": tree, "tool_tree": tools}


def test_the_role_rule():
    same = rec("sha256:1", "sha256:2")
    assert adapter.assign_role(same, same, []) == ("evidence", None)
    role, why = adapter.assign_role(rec("sha256:9", "sha256:2"), same, [])
    assert role == "historical" and "the subject tree differs" in why and "tool tree" not in why
    role, why = adapter.assign_role(rec("sha256:1", "sha256:9"), same, [])
    assert role == "historical" and "the tool tree differs" in why
    role, why = adapter.assign_role(same, same, ["the tree was not clean"])
    assert role == "historical" and "not an evidence run: the tree was not clean" in why
    role, why = adapter.assign_role(same, same, [], {"missing": ["a", "b"]})
    assert role == "historical" and "2 points of the design" in why
    role, why = adapter.assign_role(same, same, ["a local tree, not the pinned tree"])
    assert role == "excluded" and "local tree" in why


# ------------------------------------------------------------ the derived files
def test_run_json(tmp_path):
    run = copy_run("step", tmp_path / UTC)
    digest = seal.write(run)
    rj = adapter.run_json(run, f"sem-step/{UTC}", digest, MADE_BY)
    assert rj["format"] == "cbmc-run/1" and rj["made_by"] == MADE_BY
    r = rj["run"]
    assert (r["id"], r["digest"], r["app"], r["mode"], r["tree"]) == (f"sem-step/{UTC}", digest, "cbmc", "step",
                                                                      "ws-safety-770fdef")
    assert r["evidence"] is True and r["not_evidence_reasons"] == [] and r["only"] is True
    assert r["cbmc"].startswith("6.8.0") and r["sdk"]["version"] == "1.0.1"
    assert r["subject"]["zephyr"]["sem_c_blob"] == "832de2fb358b0da20351bbcd70566e992b238cc1"
    assert sorted(p["point"] for p in rj["points"]) == ["give-poll-lp64-nortc", "give-poll-lp64-rtc", "take-poll-lp64-rtc"]
    p = next(p for p in rj["points"] if p["point"] == "give-poll-lp64-nortc")
    assert p["tree"] == "ws-safety-770fdef" and p["axes"]["rtc"] == "nortc"
    rel = "points/give-poll-lp64-nortc/cbmc.txt"
    assert p["reps"] == [{"rep": 1, "log": rel, "log_sha256": seal.files(run)[rel]}]


def test_app_json(tmp_path):
    run = copy_run("reach", tmp_path / UTC)
    digest = seal.write(run)
    aj = adapter.app_json(run, "cbmc", f"sem-reach/{UTC}", digest, MADE_BY)
    assert aj["format"] == "cbmc-app-cbmc/1" and aj["app"] == "cbmc" and aj["mode"] == "reach"
    assert aj["made_by"]["adapter"] == "scripts/probatrix/cbmc/adapter.py"
    assert {p["point"] for p in aj["points"]} == {"give-poll-lp64-nortc", "take-poll-lp64-rtc"}
    assert all(p["params"] == {} and p["reps"][0]["rep"] == 1 for p in aj["points"])


def test_the_adapter_never_runs_git(tmp_path, monkeypatch):
    import subprocess
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("the adapter ran a process"))
    run = copy_run("step", tmp_path / UTC)
    digest = seal.write(run)
    adapter.run_json(run, f"sem-step/{UTC}", digest, MADE_BY)
    adapter.app_json(run, "cbmc", f"sem-step/{UTC}", digest, MADE_BY)


# ------------------------------------------------------------ the core build over the adapter
def make_tree(tmp_path, mode, list_text, probes_text=None, hypotheses=(), exp_extra=None, run_changes=None):
    """A design (one study, one experiment, kind cbmc), a repo folder with the lists, a results tree with one
    sealed run (a copy of the fixture), as in tlaplus/tests/test_tlc.py."""
    repo = tmp_path / "repo"
    (repo / "t").mkdir(parents=True)
    (repo / "t" / "configs.txt").write_text(list_text)
    (repo / "t" / "reach.txt").write_text(probes_text or "")
    design, results = repo / "design", tmp_path / "results" / "top"
    (design / "ex-e").mkdir(parents=True)
    (design / "study.yaml").write_text(yaml.safe_dump({"name": "top", "kind": "cbmc", "question": "q",
                                                       "experiments": ["e"]}))
    exp = {"name": "e", "mode": mode, "list": "t/configs.txt", "subject": ["t"], "tools": ["t"],
           "trees": ["ws-safety-770fdef"], **({"probes": "t/reach.txt"} if mode == "reach" else {}), **(exp_extra or {})}
    (design / "ex-e" / "experiment.yaml").write_text(yaml.safe_dump(exp))
    (design / "ex-e" / "experiment.md").write_text("x")
    if hypotheses:
        (design / "hypotheses.yaml").write_text(yaml.safe_dump({"hypotheses": list(hypotheses)}))
    run = copy_run(mode, results / "ex-e" / UTC)
    return repo, design, results, run


def finish(repo, design, results, run, role="evidence"):
    digest = seal.write(run)
    (results / "instance.json").write_text(json.dumps({
        "format": K.format_id("instance", 1), "instance": "top", "runs": [{"id": f"e/{UTC}", "digest": digest, "role": role}],
        "references": [], "substudies": [], "manual_verdicts": [], "notes": []}))
    project = config.Project.at(repo, design_root=design, roots=(config.Root(design, "cbmc"),))
    with config.use(project):
        tree, _ = build.build(results, log=lambda *a: None)
    return tree, json.loads((results / "study.json").read_text())


STEP_LIST = """give poll lp64 rtc -
give poll lp64 nortc z_impl_k_sem_give.overflow.1
take poll lp64 rtc -
"""
REACH_LIST = "give poll lp64 nortc z_impl_k_sem_give.overflow.1\ntake poll lp64 rtc -\n"
H1 = [{"id": "H1", "statement": "The run is evidence.", "checks": [
    {"id": "a", "experiment": "e", "metric": "evidence", "expect": {"equals": True}}]}]


def generated(sj):
    return next(h for h in sj["hypotheses"] if h["id"] == "e-generated")


def test_the_core_builds_the_step_run(tmp_path):
    repo, design, results, run = make_tree(tmp_path, "step", STEP_LIST, hypotheses=H1)
    tree, sj = finish(repo, design, results, run)
    assert tree.kind is K and tree.axis is None and sj["format"] == "cbmc-study/2"
    assert {h["id"]: h["verdict"] for h in sj["hypotheses"]} == {"H1": "confirmed", "e-generated": "confirmed"}
    gen = generated(sj)
    assert gen["checks_confirmed"] == "6 of 6"                       # verdict and failed set of 3 lines
    assert {c["id"] for c in gen["checks"]} >= {"give-poll-lp64-nortc-verdict", "give-poll-lp64-nortc-failed"}
    ej = json.loads((results / "ex-e" / "experiment.json").read_text())
    assert ej["format"] == "cbmc-experiment/2" and ej["runs"][0]["app_json"] == f"{UTC}.cbmc.json"
    assert json.loads((results / "ex-e" / f"{UTC}.cbmc.json").read_text())["format"] == "cbmc-app-cbmc/1"


def test_another_failed_set_makes_the_generated_hypothesis_wrong(tmp_path):
    repo, design, results, run = make_tree(tmp_path, "step", "give poll lp64 rtc z_impl_k_sem_give.overflow.1\n"
                                           "give poll lp64 nortc -\ntake poll lp64 rtc -\n")
    tree, sj = finish(repo, design, results, run)
    gen = generated(sj)
    assert gen["verdict"] == "wrong" and gen["checks_confirmed"] == "2 of 6"
    wrong = sorted(c["id"] for c in gen["checks"] if c["verdict"] != "confirmed")
    assert wrong == ["give-poll-lp64-nortc-failed", "give-poll-lp64-nortc-verdict", "give-poll-lp64-rtc-failed",
                     "give-poll-lp64-rtc-verdict"]


def test_the_core_builds_the_reach_run(tmp_path):
    real = lists.read_probes(config.project().repo / "tests/kernel/unit/sem/cbmc/reach.txt").by_config
    probes = "".join(f"{' '.join(c.key)} {m}\n" for c in lists.parse_configs(REACH_LIST) for m in real[c.key])
    repo, design, results, run = make_tree(tmp_path, "reach", REACH_LIST, probes)
    tree, sj = finish(repo, design, results, run)
    gen = generated(sj)
    assert gen["verdict"] == "confirmed" and gen["checks_confirmed"] == "10 of 10"
    assert "take-poll-lp64-rtc-probes-missing" in {c["id"] for c in gen["checks"]}


def test_the_core_builds_the_mutants_run(tmp_path):
    commit = "7" * 40
    text = f"give_cap16 give {commit} killed\ntake_isr_assert_removed take {commit} survived\n" \
           f"give_unlock_wrong_key give {commit} not-applicable\n"
    repo, design, results, run = make_tree(tmp_path, "mutants", text, exp_extra={"list": "t/configs.txt"})
    tree, sj = finish(repo, design, results, run)
    gen = generated(sj)
    assert gen["verdict"] == "confirmed" and gen["checks_confirmed"] == "3 of 3"
    # a mutant that survives, but the list says killed
    repo, design, results, run = make_tree(tmp_path / "b", "mutants", text.replace("take_isr_assert_removed take "
                                           f"{commit} survived", f"take_isr_assert_removed take {commit} killed"))
    tree, sj = finish(repo, design, results, run)
    assert generated(sj)["verdict"] == "wrong"


def test_a_run_that_is_not_evidence_is_still_checked(tmp_path):
    repo, design, results, run = make_tree(tmp_path, "step", STEP_LIST, hypotheses=H1)
    edit_json(run / "job.json", tree={"local": True})
    tree, sj = finish(repo, design, results, run, role="excluded")
    assert {h["id"] for h in sj["hypotheses"]} >= {"H1"}
    repo, design, results, run = make_tree(tmp_path / "b", "step", STEP_LIST, hypotheses=H1)
    edit_json(run / "job.json", repo={"dirty": True})
    tree, sj = finish(repo, design, results, run)
    assert {h["id"]: h["verdict"] for h in sj["hypotheses"]} == {"H1": "wrong", "e-generated": "confirmed"}


def test_two_builds_of_the_same_raw_files_give_the_same_digest(tmp_path):
    a = seal.write(copy_run("step", tmp_path / "a" / UTC))
    b = seal.write(copy_run("step", tmp_path / "b" / UTC))
    assert a == b
