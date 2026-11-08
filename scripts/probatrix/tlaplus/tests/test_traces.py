# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The trace check as an experiment: results.tsv of check_traces.py, the adapter for the tool traces, the lint.

check_traces.py runs against a fake java (it writes a TLC log), a fake jar and a small spec folder. TLC never runs."""

import hashlib
import importlib.util
import json
import os
import shutil
import stat
from pathlib import Path

import pytest
import yaml

from probatrix.benchmarks.studylib import lint
from probatrix.core import config
from probatrix.core.design import Design
from probatrix.tlaplus import kind, tlc

REPO = config.project().repo
TOOL = REPO / "scripts/tla/check_traces.py"
K = kind.KIND
FIX = Path(__file__).resolve().parent / "fixtures" / "lab-c20993e"
JAR = b"jar"
PIN = hashlib.sha256(JAR).hexdigest()
EXPECTED = "default test_a accept\ndefault test_b empty\npoll test_c out-of-range\npoll test_d reject\n"
FAKE_JAVA = """#!/bin/sh
echo "Model checking completed. No error has been found."
echo "1,234 distinct states found"
echo "The depth of the complete state graph search is 6."
"""


@pytest.fixture
def ct(tmp_path, monkeypatch):
    """The module check_traces with a spec folder of its own, a fake java and a fake jar."""
    s = importlib.util.spec_from_file_location("check_traces_under_test", TOOL)
    mod = importlib.util.module_from_spec(s)
    s.loader.exec_module(mod)
    spec = tmp_path / "spec"
    tools = tmp_path / "tools"
    tools.mkdir()
    (tools / "tla2tools.sha256").write_text(f"{PIN}  tla2tools.jar\n")
    (spec / "trace/ksem/default").mkdir(parents=True)
    (spec / "trace/ksem/poll").mkdir(parents=True)
    (spec / "trace/expected.txt").write_text(EXPECTED)
    kconfig = json.dumps({"object": "KSem", "symbols": {"CONFIG_POLL": "n", "CONFIG_RUNTIME_ERROR_CHECKS": "y",
                                                         "CONFIG_NO_RUNTIME_CHECKS": "n",
                                                         "CONFIG_TIMEOUT_BACKEND_DLIST": "y"}})
    (spec / "trace/ksem/default/kconfig.json").write_text(kconfig)
    (spec / "trace/ksem/poll/kconfig.json").write_text(kconfig.replace('"CONFIG_POLL": "n"', '"CONFIG_POLL": "y"'))
    call, none = json.dumps({"ev": "call", "op": "give"}), json.dumps({"ev": "test", "name": "x"})
    (spec / "trace/ksem/default/test_a.ndjson").write_text(call + "\n")
    (spec / "trace/ksem/default/test_b.ndjson").write_text(none + "\n")
    (spec / "trace/ksem/poll/test_c.ndjson").write_text(json.dumps({"ev": "call", "op": "give", "v": 2**31}) + "\n")
    (spec / "trace/ksem/poll/test_d.ndjson").write_text(call + "\n")
    jar = tmp_path / "tla2tools.jar"
    jar.write_bytes(JAR)
    java = tmp_path / "bin/java"
    java.parent.mkdir()
    java.write_text(FAKE_JAVA)
    java.chmod(java.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", f"{java.parent}:{os.environ['PATH']}")
    monkeypatch.setenv("TLA2TOOLS", str(jar))
    monkeypatch.setattr(mod, "SPEC", spec)
    monkeypatch.setattr(mod, "TOOLS", tools)
    monkeypatch.setattr(mod, "TRACE_DIR", spec / "trace")
    monkeypatch.setattr(mod, "TRACES", spec / "trace/ksem")
    monkeypatch.setattr(mod, "EXPECTED", spec / "trace/expected.txt")
    monkeypatch.setattr(mod, "tlc_busy", lambda: False)
    return mod


def test_check_writes_results_tsv_beside_summary(ct, tmp_path):
    out = tmp_path / "out"
    assert ct.check(set(), out) == 1                 # test_d is expected to be rejected, the fake accepts it
    lines = (out / "results.tsv").read_text().splitlines()
    assert lines[0].split("\t") == ["trace", "expected", "result", "verdict", "events", "distinct", "depth", "seconds"]
    rows = {r[0]: r for r in (ln.split("\t") for ln in lines[1:])}
    assert sorted(rows) == ["default/test_a", "default/test_b", "poll/test_c", "poll/test_d"]
    a = rows["default/test_a"]
    assert a[1:4] == ["accept", "accept", "as expected"] and a[4] == "1" and a[5] == "1234" and a[6] == "6"
    assert float(a[7]) >= 0 and "," not in a[7]
    assert rows["default/test_b"][1:4] == ["empty", "empty", "as expected"] and rows["default/test_b"][5:7] == ["-", "-"]
    assert rows["poll/test_c"][2] == "out-of-range"
    assert rows["poll/test_d"][1:4] == ["reject", "accept", "UNEXPECTED"]
    assert (out / "summary.md").is_file() and (out / "default__test_a.log").is_file()


def test_check_of_named_traces_writes_only_these_rows(ct, tmp_path):
    out = tmp_path / "out"
    assert ct.check({"default/test_a"}, out) == 0
    assert [ln.split("\t")[0] for ln in (out / "results.tsv").read_text().splitlines()[1:]] == ["default/test_a"]


def test_check_honours_tlc_out_and_tla2tools(ct, tmp_path, monkeypatch, capsys):
    out = tmp_path / "from-env"
    monkeypatch.setenv("TLC_OUT", str(out))
    monkeypatch.setattr("sys.argv", ["check_traces.py", "check", "default/test_b"])
    assert ct.main() == 0
    assert (out / "results.tsv").is_file()
    monkeypatch.setenv("TLA2TOOLS", str(tmp_path / "tools/tla2tools.sha256"))      # a file with another hash
    assert ct.check(set(), out) == 2
    assert "has the hash" in capsys.readouterr().err


def test_the_adapter_reads_results_tsv_of_the_trace_check(ct, tmp_path):
    out = tmp_path / "run" / "out"
    ct.check(set(), out)
    rows = tlc.read_trace_rows(out / "results.tsv")
    assert [(r["module"], r["config"]) for r in rows] == [
        ("default", "test_a"), ("default", "test_b"), ("poll", "test_c"), ("poll", "test_d")]
    assert rows[0]["workers"] == "1" and rows[0]["violated"] == "-" and rows[0]["events"] == "1"
    assert tlc.read_trace_rows(tmp_path / "none.tsv") == []
    short = tmp_path / "s.tsv"
    short.write_text("h\nonly\ttwo\n")
    assert tlc.read_trace_rows(short) == []


def test_the_adapter_gives_the_same_values_as_for_a_model_line(tmp_path):
    run = tmp_path / "run"
    shutil.copytree(FIX, run)
    (run / "expected.txt").unlink()
    job = json.loads((run / "job.json").read_text())
    job.update(tool="traces")
    (run / "job.json").write_text(json.dumps(job))
    (run / "out/results.tsv").write_text(
        "trace\texpected\tresult\tverdict\tevents\tdistinct\tdepth\tseconds\n"
        "default/test_a\taccept\taccept\tas expected\t7\t12\t5\t0.4\n"
        "default/test_b\tempty\tempty\tas expected\t0\t-\t-\t0.0\n")
    raw = tlc.Raw(run)
    assert raw.tool == "traces" and raw.log(raw.rows[0]) == "out/default__test_a.log"
    app = tlc.app_json(run, "tlc", "tr/x", "sha256:d", {})
    assert app["tool"] == "traces" and [p["point"] for p in app["points"]] == ["default:test_a", "default:test_b"]
    v = app["points"][0]["reps"][0]["values"]
    assert v == {"verdict": "accept", "expected": "accept", "evidence": True, "runner_verdict": "as expected",
                 "states": 12, "depth": 5, "seconds": 0.4, "workers": 1, "events": 7}
    assert app["points"][1]["reps"][0]["values"]["verdict"] == "empty"
    assert "events" in kind.VALUES and K.known("events", None)
    assert tlc.evidence_of(raw) == (True, [])             # the evidence rule is the rule of the model runs


# ------------------------------------------------------------ the design
def test_the_experiment_has_a_list_with_a_verdict_of_the_trace_check_for_each_line():
    pts = K.points(Design(REPO / "validation/formal/kernel-spec").experiment("trace-ksem").data)
    assert {p["expected"] for p in pts} <= {"accept", "reject", "empty", "out-of-range"} | {
        p["expected"] for p in pts if p["expected"].startswith("fail:")}
    assert {p["id"].split(":")[0] for p in pts} == {"default", "poll", "no_runtime_checks"}


def test_a_trace_list_with_another_verdict_is_an_error(tmp_path):
    exp = Design(REPO / "validation/formal/kernel-spec").experiment("trace-ksem").data
    bad = tmp_path / "expected.txt"
    bad.write_text("default test_a pass\n")
    with config.use(config.project().with_(repo=tmp_path)):
        with pytest.raises(SystemExit, match="not accept, reject, empty, out-of-range or fail"):
            K.lines({**exp, "list": "expected.txt"})


def test_the_lint_checks_the_list_of_the_tool_traces(tmp_path):
    root = tmp_path / "kernel-spec"
    shutil.copytree(REPO / "validation/formal/kernel-spec", root)
    path = root / "st-code-conformance/ex-trace-ksem/experiment.yaml"
    d = yaml.safe_load(path.read_text())

    def errors():
        with config.use(config.project().with_(roots=(config.Root(root, "tlaplus"),))):
            return [p.text for p in lint.lint(root)]

    assert errors() == []
    d.update(list="spec/tla/verification/mc/expected.txt", subject=[*d["subject"], "spec/tla/verification/mc"])
    path.write_text(yaml.safe_dump(d))
    assert any("the tool traces reads its list from spec/tla/verification/trace/expected.txt" in t for t in errors())


def test_the_generated_checks_of_the_trace_experiment_are_verdict_checks():
    exp = Design(REPO / "validation/formal/kernel-spec").experiment("trace-ksem").data
    got = K.generated_checks(exp)
    assert got and all(c["metric"] == "verdict" and c["select"]["point"] == c["id"].removesuffix("-verdict")
                       for c in got)


# ------------------------------------------------------------ the Kconfig values of the build
MAPPING = [("CONFIG_POLL", "y", "Poll", "TRUE"), ("CONFIG_POLL", "n", "Poll", "FALSE"),
           ("CONFIG_RUNTIME_ERROR_CHECKS", "y", "RuntimeChecks", "TRUE"),
           ("CONFIG_NO_RUNTIME_CHECKS", "y", "RuntimeChecks", "FALSE"),
           ("CONFIG_TIMEOUT_BACKEND_DLIST", "y", "Backend", '"DLIST"'), ("CONFIG_USE_SWITCH", "y", "UseSwitch", "TRUE")]


def symbols(**kw):
    base = {"CONFIG_POLL": "n", "CONFIG_RUNTIME_ERROR_CHECKS": "y", "CONFIG_NO_RUNTIME_CHECKS": "n",
            "CONFIG_TIMEOUT_BACKEND_DLIST": "y", "CONFIG_USE_SWITCH": None}
    return {"symbols": {**base, **kw}}


def test_the_constants_come_from_the_kconfig_values(ct):
    got = ct.constants_of(symbols(), MAPPING)
    assert got == {"Poll": "FALSE", "RuntimeChecks": "TRUE", "Backend": '"DLIST"'}      # UseSwitch is explicit in the module
    got = ct.constants_of(symbols(CONFIG_POLL="y", CONFIG_RUNTIME_ERROR_CHECKS="n", CONFIG_NO_RUNTIME_CHECKS="y"), MAPPING)
    assert got["Poll"] == "TRUE" and got["RuntimeChecks"] == "FALSE"


def test_a_constant_without_a_kconfig_value_or_with_two_is_an_error(ct):
    with pytest.raises(ValueError, match="RuntimeChecks"):
        ct.constants_of(symbols(CONFIG_RUNTIME_ERROR_CHECKS=None), MAPPING)
    with pytest.raises(ValueError, match="two values"):
        ct.constants_of(symbols(CONFIG_NO_RUNTIME_CHECKS="y"), MAPPING)


def test_the_config_name_is_made_from_the_constants(ct):
    name = ct.config_name
    assert name({"Poll": "FALSE", "RuntimeChecks": "TRUE"}) == "default"
    assert name({"Poll": "TRUE", "RuntimeChecks": "TRUE"}) == "poll"
    assert name({"Poll": "FALSE", "RuntimeChecks": "FALSE"}) == "no_runtime_checks"
    assert name({"Poll": "TRUE", "RuntimeChecks": "FALSE"}) == "poll_no_runtime_checks"


def test_the_real_map_gives_the_constants_of_the_three_configs(ct):
    for sym, want in (({"CONFIG_POLL": "n"}, "default"),
                      ({"CONFIG_POLL": "y"}, "poll"),
                      ({"CONFIG_POLL": "n", "CONFIG_RUNTIME_ERROR_CHECKS": "n", "CONFIG_NO_RUNTIME_CHECKS": "y"},
                       "no_runtime_checks")):
        assert ct.config_name(ct.constants_of(symbols(**sym))) == want


def test_the_cfg_has_the_constants_of_the_kconfig_values(ct, tmp_path):
    cfg = tmp_path / "x.cfg"
    ct.write_cfg(tmp_path / "t.ndjson", [], cfg, {"Poll": "TRUE", "RuntimeChecks": "FALSE", "Backend": '"DLIST"'})
    text = cfg.read_text()
    assert "    Poll = TRUE\n    RuntimeChecks = FALSE\n    Backend = \"DLIST\"\n" in text and "TraceFile" in text


def test_record_writes_the_kconfig_json_and_names_the_config_from_it(ct, tmp_path):
    build = tmp_path / "tw" / "x" / "some.scenario"
    build.mkdir(parents=True)
    ev = [{"ev": "test", "name": "t1"}, {"ev": "end"}]
    (build / "handler.log").write_text("".join("KTRACE " + json.dumps(e) + "\n" for e in ev))
    (build / "trace_kconfig.json").write_text(json.dumps(symbols(CONFIG_POLL="y")))
    other = tmp_path / "tw" / "y" / "no.trace"
    other.mkdir(parents=True)
    (other / "handler.log").write_text("KTRACE " + json.dumps(ev[0]) + "\n")       # no trace_kconfig.json: not a trace scenario
    traces = tmp_path / "rec"
    assert ct.record(tmp_path / "tw", traces) == 0
    assert (traces / "poll" / "t1.ndjson").is_file() and json.loads((traces / "poll" / "kconfig.json").read_text())["symbols"]
    assert [p.name for p in traces.iterdir()] == ["poll"]
    assert ct.record(tmp_path / "none", traces) == 2


def test_check_stops_without_the_kconfig_json(ct, tmp_path):
    (ct.TRACES / "default" / "kconfig.json").unlink()
    with pytest.raises(SystemExit, match="kconfig.json is missing"):
        ct.check({"default/test_a"}, tmp_path / "out")


# ------------------------------------------------------------ kconfig_snapshot.py
SNAPSHOT = REPO / "scripts/tla/kconfig_snapshot.py"


def load_snapshot():
    s = importlib.util.spec_from_file_location("kconfig_snapshot_under_test", SNAPSHOT)
    mod = importlib.util.module_from_spec(s)
    s.loader.exec_module(mod)
    return mod


def test_the_snapshot_has_the_values_of_the_symbols_of_the_object_and_its_modules(tmp_path):
    snap = load_snapshot()
    dot = tmp_path / ".config"
    dot.write_text('CONFIG_POLL=y\n# CONFIG_NO_RUNTIME_CHECKS is not set\nCONFIG_RUNTIME_ERROR_CHECKS=y\n'
                   'CONFIG_MP_MAX_NUM_CPUS=1\nCONFIG_TIMEOUT_BACKEND_DLIST=y\n# CONFIG_TIMEOUT_BACKEND_MINHEAP is not set\n')
    data = snap.snapshot("KSem", dot)
    assert data["object"] == "KSem" and {"KSem", "Waitable", "Scheduler", "Timeout"} <= set(data["modules"])
    s = data["symbols"]
    assert (s["CONFIG_POLL"], s["CONFIG_NO_RUNTIME_CHECKS"], s["CONFIG_RUNTIME_ERROR_CHECKS"]) == ("y", "n", "y")
    assert s["CONFIG_MP_MAX_NUM_CPUS"] == "1" and s["CONFIG_TIMEOUT_BACKEND_MINHEAP"] == "n"
    assert s["CONFIG_USE_SWITCH"] is None            # the .config does not know the symbol
    assert sorted(s) == list(s)


def test_the_snapshot_symbols_are_the_symbols_of_the_kconfig_map():
    snap = load_snapshot()
    named = set(snap.symbols_of(snap.used_modules("KSem")))
    s = importlib.util.spec_from_file_location("kconfig_map_under_test", REPO / "scripts/tla/kconfig_map.py")
    kmap = importlib.util.module_from_spec(s)
    s.loader.exec_module(kmap)
    mapped = set(kmap.read())
    assert {"CONFIG_POLL", "CONFIG_RUNTIME_ERROR_CHECKS", "CONFIG_NO_RUNTIME_CHECKS"} <= named <= mapped


def test_the_snapshot_of_an_unknown_object_is_an_error(tmp_path):
    snap = load_snapshot()
    (tmp_path / ".config").write_text("")
    with pytest.raises(ValueError, match="no module Nope"):
        snap.snapshot("Nope", tmp_path / ".config")
