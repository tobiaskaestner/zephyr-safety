# Copyright (c) 2026 inovex GmbH
#
# SPDX-License-Identifier: Apache-2.0

"""Tests of tlc_runs: the table of the runs and the matrix of the checks."""

import html
import re
from pathlib import Path

import pytest

from tlc_runs import read_cfg, read_models, read_traces, record_fields

SCRIPTS = Path(__file__).resolve().parents[3] / "scripts" / "tla"
ROOT = Path(__file__).parent / "roots" / "test-tlc-runs"
RUNS = pytest.mark.sphinx("html", testroot="tlc-runs", freshenv=True,
                          confoverrides={"tlc_runs_scripts": str(SCRIPTS)})


def tables(app):
    """The tables of the page: a list of rows, each a list of cell texts."""
    page = (Path(app.outdir) / "index.html").read_text()
    out = []
    for table in re.findall(r"<table.*?</table>", page, re.S):
        rows = []
        for row in re.findall(r"<tr.*?</tr>", table, re.S):
            cells = re.findall(r"<t[hd].*?</t[hd]>", row, re.S)
            rows.append([re.sub(r"\s+", " ", html.unescape(re.sub("<[^>]+>", "", c))).strip() for c in cells])
        out.append(rows)
    return out


def test_read_cfg():
    comment, checks = read_cfg(ROOT / "mc" / "m" / "configs" / "MCA_ok.cfg")
    # The first comment lines only; the names of a keyword go on across
    # lines, comments and trailing comments.
    assert comment == "The counter up to 2, with the option FOO."
    assert checks == ["Inv_TypeOK", "Inv_Small"]


def test_read_models():
    defined, aliases = read_models(ROOT / "mc" / "m")
    assert defined["Inv_Small"] == "MCA"
    assert defined["Reach_Two"] == "MCAReach"
    assert aliases == {"L!Small": "Inv_Small"}


@RUNS
def test_the_test_project_builds_without_warnings(app, warning):
    app.build()
    assert warning.getvalue() == ""


@RUNS
def test_the_table_of_the_runs(app):
    app.build()
    runs = tables(app)[0]
    assert runs[0] == ["Run", "Configuration", "Expected"]
    assert runs[1] == ["ok", "The counter up to 2, with the option FOO.", "pass (states 3, depth 3)"]
    # The violated name behind an alias is the alias. An expected violation
    # reads by its reason.
    assert runs[2] == ["bad", "The counter without a bound.",
                       "outside the assumption of use: violation of Inv_Small; tags: slow"]
    assert runs[3] == ["mutant", "A planted fault.", "the fault detected: violation of Inv_TypeOK"]
    # A configuration comment is plain text: a wildcard is no emphasis.
    assert runs[4] == ["finding", "A design finding (as the runs p7_* and *_pendsv).", "violation of Inv_Small"]


@RUNS
def test_the_matrix_of_the_checks(app):
    app.build()
    matrix, probes = tables(app)[1], tables(app)[4]
    assert matrix == [["Checks", "ok", "bad", "mutant", "finding"],
                      ["Inv_TypeOK", "✓", "", "✗", ""],
                      ["Inv_Small", "✓", "✗", "", "✗"]]
    # Each probe of a run with expect: probes is expected to be violated.
    assert probes == [["Checks", "default"], ["Reach_Two", "✗"]]


@RUNS
def test_the_sensitivity_runs(app):
    app.build()
    page = (Path(app.outdir) / "index.html").read_text()
    text = re.sub(r"\s+", " ", html.unescape(re.sub("<[^>]+>", "", page)))
    # Not in the table of the runs and not in the matrix (its checks are the
    # checks of its base), but in a table of its own, without the copy of the
    # comment of its base.
    assert all("ok_sens" not in row[0] for row in tables(app)[0] + tables(app)[1])
    assert ["ok_sens", "ok", "The counter up to 3 (sensitivity of ok).", "pass; tags: sensitivity"] in tables(app)[2]
    assert "The comment of the base" not in text
    # Its result: in the table of the sensitivity runs of the results.
    assert "Sensitivity runs" in text


@pytest.mark.sphinx("html", testroot="tlc-runs", freshenv=True,
                    confoverrides={"tlc_runs_scripts": str(SCRIPTS), "tlc_matrix_columns": 3})
def test_the_matrix_in_blocks(app):
    app.build()
    # 4 runs and at most 3 a block: two blocks of 2, each with the checks of its runs.
    assert tables(app)[1] == [["Checks", "ok", "bad"], ["Inv_TypeOK", "✓", ""], ["Inv_Small", "✓", "✗"]]
    assert tables(app)[2] == [["Checks", "mutant", "finding"], ["Inv_TypeOK", "✗", ""], ["Inv_Small", "", "✗"]]


@RUNS
def test_names_link_to_the_module_that_defines_them(app):
    app.build()
    page = (Path(app.outdir) / "index.html").read_text()
    # Inv_Small of the matrix and of "violation of": defined in MCA. Reach_Two:
    # defined in MCAReach.
    assert page.count('href="#tla-MCA-Inv_Small"') >= 4
    assert 'href="#tla-MCAReach-Reach_Two"' in page
    # The prose links of tla_domain in the comment of a configuration.
    assert re.search(r'<code class="code[^"]*"><span class="pre">FOO</span></code>', page)


# The test changes the files of the project: a copy of its own (srcdir).
@pytest.mark.sphinx("html", testroot="tlc-runs", srcdir="tlc-runs-no-module", freshenv=True,
                    confoverrides={"tlc_runs_scripts": str(SCRIPTS)})
def test_a_module_without_runs_warns(app, warning):
    (Path(app.srcdir) / "index.rst").write_text("Runs\n====\n\n.. tlc-runs:: m\n   :module: MCB\n")
    app.build()
    assert "tlc-runs: no run of MCB" in warning.getvalue()


# The test changes the files of the project: a copy of its own (srcdir).
@pytest.mark.sphinx("html", testroot="tlc-runs", srcdir="tlc-runs-bad-file", freshenv=True,
                    confoverrides={"tlc_runs_scripts": str(SCRIPTS)})
def test_a_bad_file_warns(app, warning):
    # A configuration without a run: the check of mc_runs.py.
    (Path(app.srcdir) / "mc" / "m" / "configs" / "MCA_extra.cfg").write_text("INVARIANT Inv_TypeOK\n")
    app.build()
    assert "has no run MCA:extra" in warning.getvalue()


def test_read_traces():
    traces = read_traces((ROOT / "tlc-out" / "MCA_bad.log").read_text())
    assert len(traces) == 1
    trace = traces[0]
    assert trace.prop == "L!Small" and trace.loop is None
    assert [(n, a) for n, a, _ in trace.states] == [
        (1, "Initial predicate"),
        (2, "Next line 13, col 1 to line 13, col 20 of module MCA"),
        (3, "Next line 13, col 1 to line 13, col 20 of module MCA")]
    # A value on more than one line is one value.
    assert trace.states[0][2] == [["x", "0"], ["y", "[ a |-> 1,\n  b |-> 2 ]"]]
    assert trace.states[1][2] == [["x", "1"], ["y", '[ a |-> "inc",\n  b |-> <<>> ]']]
    # A spec with one variable: TLC writes the variable without "/\\".
    probe = read_traces((ROOT / "tlc-out" / "MCAReach_default.log").read_text())[0]
    assert probe.prop == "Reach_Two" and probe.states[2][2] == [["x", "2"]]


def test_record_fields():
    assert record_fields('[ a |-> "x, y",\n  b |-> <<1, [c |-> 2]>>, d |-> {} ]') == {
        "a": '"x, y"', "b": "<<1, [c |-> 2]>>", "d": "{}"}
    assert record_fields("<<1, 2>>") == {}


def test_read_traces_of_a_lasso():
    log = """Error: Temporal property Live is violated.
Error: The following behavior constitutes a counter-example:
State 1: <Initial predicate>
x = 0

State 2: <Next>
x = 1

Back to state 1: <Next>

Error: Temporal property Live2 was violated.
Error: The following behavior constitutes a counter-example:
State 1: <Initial predicate>
x = 0

State 2: Stuttering
"""
    first, second = read_traces(log)
    assert (first.prop, len(first.states), first.loop) == ("Live", 2, 1)
    assert (second.prop, len(second.states), second.loop) == ("Live2", 1, "stutter")


@RUNS
def test_the_results(app):
    app.build()
    results = tables(app)[5]
    assert results[0] == ["Run", "Verdict", "Result", "States", "Depth", "Time (s)", "Traces"]
    # :module: keeps the runs of one model, named by their configuration.
    assert results[1:] == [["ok", "as expected", "pass", "3", "3", "0.4", "—"],
                           ["bad", "as expected", "violation of L!Small", "4", "4", "0.5", "1"],
                           # A run that is not in results.tsv.
                           ["mutant", "not run", "—", "—", "—", "—", "—"],
                           ["finding", "UNEXPECTED (pass)", "pass", "3", "3", "0.4", "—"]]
    # The sensitivity runs: a table of their own.
    assert tables(app)[6][1:] == [["ok_sens", "not run", "—", "—", "—", "—", "—"]]
    assert tables(app)[7][1:] == [["default", "as expected", "each probe violated", "3", "3", "0.3", "1"]]
    page = (Path(app.outdir) / "index.html").read_text()
    # The unexpected verdict is strong.
    assert "<strong>UNEXPECTED (pass)</strong>" in page


@RUNS
def test_the_summary_of_the_results(app):
    app.build()
    page = (Path(app.outdir) / "index.html").read_text()
    text = re.sub(r"\s+", " ", html.unescape(re.sub("<[^>]+>", "", page)))
    assert "TLC 2026.10.20.183001 (rev: d2e1472)" in text
    assert "6 runs, 3 as expected, 1 unexpected, 2 not run." in text


@RUNS
def test_the_traces(app):
    app.build()
    page = (Path(app.outdir) / "index.html").read_text()
    text = re.sub(r"\s+", " ", html.unescape(re.sub("<[^>]+>", "", page)))
    assert "MCA:bad: L!Small violated (3 states)" in text
    assert "MCAReach:default: Reach_Two reached (3 states)" in text
    # The first state has all variables, a later state the ones that change.
    # The title of a step: the fields of the variable of tlc_trace_step if the
    # step changes it (a string without quotes, an empty value left out), else
    # the label of TLC.
    assert "State 2 (a: inc): the variables that change." in text
    assert "State 3 (Next line 13, col 1 to line 13, col 20 of module MCA): no variable changes." in text
    # The link of the table goes to the dropdown.
    assert 'href="#tlc-trace-mca-bad-1"' in page and 'id="tlc-trace-mca-bad-1"' in page


@pytest.mark.sphinx("html", testroot="tlc-runs", freshenv=True,
                    confoverrides={"tlc_runs_scripts": str(SCRIPTS), "tlc_results_dir": None})
def test_without_results(app, warning):
    app.build()
    page = (Path(app.outdir) / "index.html").read_text()
    assert "This build has no output of a TLC run" in page
    assert "No results (no output of a TLC run in this build)." in page
    assert warning.getvalue() == ""
