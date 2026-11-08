# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The JUnit XML report of run_tlc.sh (scripts/tla/tlc_report.py), from a results.tsv without TLC."""

import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

import pytest

from probatrix.tlaplus.tests.mcfake import MC, REAL, write_mc

RUNS = """M a pass states=3 depth=2 tags=slow,big
M b fail:Inv
M c pass
M d pass
"""
HEAD = ("module\tconfig\texpected\tresult\tverdict\tviolated\tdistinct\tdepth\ttrace\tlasso\tcollision_calculated\t"
        "collision_actual\tseconds\tworkers\theap\n")
ROWS = [
    "M\ta\tpass\tpass\tas expected\t-\t3\t2\t-\t-\t1E-20\t-\t1.5\t1\t4g",
    "M\tb\tfail:Inv\tpass\tUNEXPECTED (pass)\t-\t9\t4\t-\t-\t1E-20\t-\t0.5\t1\t-",
    "M\tc\tpass\terror\tUNEXPECTED (error)\t-\t?\t?\t-\t-\t-\t-\t2\t1\t-",
    "M\td\tpass\tmissing\tUNEXPECTED (no result)\t-\t?\t?\t-\t-\t-\t-\t0\t1\t-",
]


@pytest.fixture
def out(tmp_path):
    write_mc(tmp_path, RUNS)
    shutil.copy(REAL / "scripts/tla/tlc_report.py", tmp_path / "scripts/tla/tlc_report.py")
    o = tmp_path / "out"
    o.mkdir()
    (o / "results.tsv").write_text(HEAD + "\n".join(ROWS) + "\n")
    return o


def report(out, *args):
    repo = out.parent
    subprocess.run([sys.executable, str(repo / "scripts/tla/tlc_report.py"), str(out), str(repo / MC),
                    "--suite", "mc", *args], check=True)
    return ET.parse(out / "tlc_report.xml").getroot()


def props(el):
    return {p.get("name"): p.get("value") for p in el.find("properties")}


def test_one_testcase_for_each_row(out):
    top = report(out, "--exclude-tags", "slow", "--jar-hash", "abc")
    suite = top.find("testsuite")
    assert suite.get("name") == "tlc.mc"
    for el in (top, suite):
        assert (el.get("tests"), el.get("failures"), el.get("errors"), el.get("skipped"), el.get("time")) \
            == ("4", "1", "2", "0", "4")
    assert props(suite) == {"suite": "mc", "folder": "", "tags": "", "exclude_tags": "slow",
                            "tla2tools": "abc"}
    cases = suite.findall("testcase")
    assert [(c.get("classname"), c.get("name"), c.get("time")) for c in cases] == [
        ("mc.kernel.sem.M", "a", "1.5"), ("mc.kernel.sem.M", "b", "0.5"), ("mc.kernel.sem.M", "c", "2"),
        ("mc.kernel.sem.M", "d", "0")]
    assert props(cases[0]) == {"expected": "pass", "result": "pass", "violated": "-", "distinct": "3", "depth": "2",
                               "trace": "-", "lasso": "-", "workers": "1", "heap": "4g", "tags": "slow,big"}


def test_an_unexpected_result_is_a_failure_and_no_result_is_an_error(out):
    cases = report(out).find("testsuite").findall("testcase")
    assert [c.tag for c in cases[0]] == ["properties"]
    failure = cases[1].find("failure")
    assert failure.get("message") == "UNEXPECTED (pass)" and failure.get("type") == "unexpected"
    assert "expected: fail:Inv" in failure.text and "log:      M_b.log" in failure.text
    assert [(c.find("error").get("type"), c.find("error").get("message")) for c in cases[2:]] == [
        ("error", "UNEXPECTED (error)"), ("missing", "UNEXPECTED (no result)")]
