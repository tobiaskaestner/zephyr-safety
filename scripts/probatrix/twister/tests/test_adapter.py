# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The adapter (adapter.py) over the raw run in tests/fixtures, and the core build over it.

The fixture run-unit is cut down from a real twister run (2026-11-01, Zephyr 770fdef1567, unit_testing): some
suites and some of their test cases. The suite kernel.unit.sem.all is edited: two of its test cases have the
status failed, as the poll-reset tests have on a newer tree. The group zephyr has no twister.json: twister
did not start.
"""

import json
import shutil
from pathlib import Path

import pytest

from probatrix.core import seal
from probatrix.twister import adapter
from probatrix.twister import kind as kindmod

K = kindmod.KIND
FIXTURES = Path(__file__).resolve().parent / "fixtures"
MADE_BY = {"tool": "scripts/probatrix/study.py", "safety_rev": "0" * 40}
CLEAR = "kernel.unit.sem.all.sem_unit.test_poll_reset_signals_after_clear"
WAKE = "kernel.unit.sem.all.sem_unit.test_poll_reset_signals_after_wake"


def copy_run(dst):
    shutil.copytree(FIXTURES / "run-unit", dst)
    return dst


def edit_json(path, fn):
    d = json.loads(Path(path).read_text())
    fn(d)
    Path(path).write_text(json.dumps(d))


def values(pid, tmp_path, evidence=True, edit=None):
    run = copy_run(tmp_path / "r")
    if edit:
        edit(run)
    raw = adapter.Raw(run)
    return adapter.values_of(raw, next(p for p in raw.points if p["id"] == pid), evidence)


# ------------------------------------------------------------ the suites
def test_a_passed_suite(tmp_path):
    v = values("kernel.unit.sem@unit_testing", tmp_path)
    assert (v["status"], v["cases"], v["passed"], v["bad"], v["bad_cases"]) == ("passed", 3, 3, 0, "-")
    assert v["exit"] == 1 and v["evidence"] is True and v["reason"] == "-"
    assert v["zephyr_version"] == "v4.4.0-13511-g770fdef15673" and v["toolchain"] == "zephyr/gnu"
    assert v["execution_time"] >= 0 and v["build_time"] > 0
    assert set(v) <= set(kindmod.VALUES)


def test_a_skipped_case_that_the_list_allows_is_not_bad(tmp_path):
    v = values("kernel.unit.sem.poll@unit_testing", tmp_path)
    assert (v["status"], v["cases"], v["passed"], v["skipped"], v["bad"]) == ("passed", 4, 2, 2, 0)


def test_a_skipped_case_that_the_list_does_not_allow_is_bad(tmp_path):
    v = values("kernel.unit.sem.trace@unit_testing", tmp_path)
    assert (v["status"], v["skipped"], v["bad"]) == ("passed", 1, 1)
    assert v["bad_cases"] == "kernel.unit.sem.trace.sem_unit.init_no_runtime_checks_accepts_invalid"
    assert v["reason"] == "ztest skip"


def test_failed_cases_are_bad_and_named_sorted(tmp_path):
    v = values("kernel.unit.sem.all@unit_testing", tmp_path)
    assert (v["status"], v["cases"], v["passed"], v["failed"], v["bad"]) == ("failed", 3, 1, 2, 2)
    assert v["bad_cases"] == f"{CLEAR},{WAKE}"


def test_allow_skipped_does_not_allow_a_failure(tmp_path):
    v = values("kernel.unit.sem.all@unit_testing", tmp_path)          # its list line has allow=skipped
    assert v["bad"] == 2


def test_a_suite_that_is_not_in_the_file_is_missing(tmp_path):
    v = values("kernel.unit.sem.userspace@unit_testing", tmp_path)
    assert (v["status"], v["cases"], v["bad"]) == ("missing", 0, 1)
    assert v["reason"] == "no such suite in twister.json" and v["exit"] == 1


def test_a_group_without_a_twister_json_is_missing(tmp_path):
    v = values("kernel.semaphore@native_sim", tmp_path)
    assert (v["status"], v["bad"], v["exit"], v["reason"]) == ("missing", 1, 2, "no twister.json")
    assert v["zephyr_version"] == "-" and v["toolchain"] == "-"


def test_the_evidence_flag_is_passed_on(tmp_path):
    assert values("kernel.unit.sem@unit_testing", tmp_path, evidence=False)["evidence"] is False


def suite(status, cases, name="s"):
    return {"name": name, "platform": "unit_testing/unit_testing", "path": "../r/t/u", "status": status,
            "testcases": [{"identifier": f"{name}.{i}", "status": c} for i, c in enumerate(cases)]}


@pytest.mark.parametrize("status, cases, allow, bad", [
    ("passed", ["passed"], (), 0),
    ("passed", [], (), 1),                       # nothing ran
    ("failed", [], (), 1),
    ("error", [], (), 1),                        # a build error has no test case
    ("failed", ["passed"], (), 1),               # the suite failed, no case says why
    ("skipped", [], (), 1),
    ("skipped", [], ("skipped",), 0),
    ("filtered", [], (), 1),
    ("filtered", [], ("filtered",), 0),
    ("filtered", [None], ("filtered",), 1),      # a case without a status is not allowed
    ("filtered", ["filtered", "filtered"], ("filtered",), 0),
    ("passed", ["passed", "skipped", "failed", "error"], ("skipped",), 2),
    ("passed", ["passed", "blocked"], (), 1),
])
def test_the_count_of_bad(status, cases, allow, bad):
    assert adapter.case_values(suite(status, cases), allow)["bad"] == bad


def test_a_suite_that_did_not_build_names_only_some_cases():
    v = adapter.case_values(suite("error", ["blocked"] * 14))
    assert v["bad"] == 14 and v["bad_cases"].endswith(",+4 more") and v["bad_cases"].count(",") == 10


def test_the_counts_by_status():
    v = adapter.case_values(suite("failed", ["passed", "failed", "error", "skipped", "filtered", "blocked", None]))
    assert (v["cases"], v["passed"], v["failed"], v["error"], v["skipped"], v["filtered"], v["other"]) == (7, 1, 1, 1, 1, 1, 2)


def test_a_long_reason_is_cut():
    s = suite("error", [])
    s["reason"] = "x " * 300
    r = adapter.case_values(s)["reason"]
    assert len(r) == adapter.REASON_MAX and r.endswith("...")


def test_the_suite_is_found_by_scenario_platform_and_path():
    doc = {"testsuites": [
        {"name": "a.b", "platform": "native_sim/native", "path": "../z/tests/x/one", "status": "passed"},
        {"name": "a.b", "platform": "native_sim/native", "path": "../z/tests/x/two", "status": "failed"},
        {"name": "tests/y/a.b", "platform": "qemu_x86/atom", "path": "../z/tests/y", "status": "skipped"}]}
    find = lambda path, sc, pl: (adapter.find_suite(doc, {"path": path, "scenario": sc, "platform": pl}) or {}).get("status")  # noqa: E731
    assert find("tests/x/one", "a.b", "native_sim") == "passed"
    assert find("tests/x/two", "a.b", "native_sim") == "failed"
    assert find("tests/x/one", "a.b", "native") is None
    assert find("tests/x/three", "a.b", "native_sim") is None
    assert find("tests/y", "a.b", "qemu_x86") == "skipped"            # a name with the path in front
    assert find("tests/x/one", "b", "native_sim") is None             # not the end of a name part
    assert find("x/one", "a.b", "native_sim") == "passed"             # the path is matched at its end
    assert adapter.find_suite(None, {"path": "p", "scenario": "s", "platform": "p"}) is None


def test_a_twister_json_that_is_not_json_is_none(tmp_path):
    f = tmp_path / "t.json"
    f.write_text("{not json")
    assert adapter.load_twister(f) is None and adapter.load_twister(tmp_path / "none.json") is None
    f.write_text("[1]")
    assert adapter.load_twister(f) is None


# ------------------------------------------------------------ evidence
def test_the_evidence_rule():
    ok = {"repo": {"rev": "a", "dirty": False}, "tree": {"rev": "p", "pin": "p", "dirty": False, "local": False},
          "status": "complete"}
    assert adapter.evidence_reasons(ok) == []
    bad = {"repo": {"rev": "a", "dirty": True}, "tree": {"rev": "q", "pin": "p", "dirty": True, "local": False},
           "status": "incomplete"}
    assert len(adapter.evidence_reasons(bad)) == 4
    assert adapter.evidence_reasons({**ok, "tree": {**ok["tree"], "local": True}}) == ["a local tree, not the pinned tree"]


def test_a_failed_test_is_not_a_reason_against_evidence(tmp_path):
    raw = adapter.Raw(copy_run(tmp_path / "r"))
    assert adapter.evidence_of(raw) == (True, [])


def test_the_role_follows_the_rule_of_cbmc():
    rec = {"subject_tree": "a", "tool_tree": "b", "revision": "r" * 40}
    assert adapter.assign_role(rec, rec, []) == ("evidence", None)
    role, why = adapter.assign_role({**rec, "subject_tree": "x"}, rec, [])
    assert role == "historical" and "subject tree differs" in why
    assert adapter.assign_role(rec, rec, ["a local tree, not the pinned tree"])[0] == "excluded"


# ------------------------------------------------------------ the derived files
def test_run_json(tmp_path):
    run = copy_run(tmp_path / "r")
    digest = seal.write(run)
    rj = adapter.run_json(run, "sem-unit/20261101T120000Z", digest, MADE_BY)
    assert rj["format"] == "twister-run/1" and rj["run"]["app"] == "twister" and rj["run"]["evidence"] is True
    assert rj["run"]["tree"] == "ws-safety-770fdef" and rj["run"]["experiment"] == "sem-unit"
    assert rj["run"]["groups"] == [{"root": "safety", "exit": 1, "seconds": 120.5},
                                   {"root": "zephyr", "exit": 2, "seconds": 1.5}]
    pts = {p["point"]: p for p in rj["points"]}
    assert len(pts) == 7 and pts["kernel.unit.sem@unit_testing"]["tree"] == "ws-safety-770fdef"
    rep = pts["kernel.unit.sem@unit_testing"]["reps"][0]
    assert rep["log"] == "twister/safety/out/twister.json" and len(rep["log_sha256"]) == 64
    assert pts["kernel.semaphore@native_sim"]["reps"][0]["log"] == "twister/zephyr/run.log"
    assert pts["kernel.semaphore@native_sim"]["axes"]["root"] == "zephyr"


def test_app_json(tmp_path):
    run = copy_run(tmp_path / "r")
    aj = adapter.app_json(run, "twister", "sem-unit/20261101T120000Z", "sha256:x", MADE_BY)
    assert aj["format"] == "twister-app-twister/1" and aj["made_by"]["adapter"] == adapter.ADAPTER
    pts = {p["point"]: p for p in aj["points"]}
    assert pts["kernel.unit.sem.all@unit_testing"]["reps"][0]["values"]["bad"] == 2
    assert all(p["reps"][0]["rep"] == 1 for p in aj["points"])


def test_the_provider_reads_a_value_of_the_app_json_by_name(tmp_path):
    run = copy_run(tmp_path / "r")
    aj = adapter.app_json(run, "twister", "sem-unit/20261101T120000Z", "sha256:x", MADE_BY)
    rep = next(p for p in aj["points"] if p["point"] == "kernel.unit.sem.all@unit_testing")["reps"][0]
    assert K.value(rep, "bad", None) == 2 and K.value(rep, "bad_cases", None).startswith(CLEAR)
