# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The TLC runs of a folder of spec/tla/verification/mc: a table of the runs
and a matrix of the checks.

.. tlc-runs:: kernel/sem
   :module: MCKSem

The runs are the runs of the file mc.yaml of the folder (relative to
``tlc_runs_suite``), in the order of the file; :module: keeps the runs of one
model.

The table of the runs has one row per run: the configuration, its first
comment (what the run is for) and the expected result, with the expected
states and depth and the tags. An expected violation reads by its reason:
"the fault detected" (expect: detected, a mutant), "outside the assumption
of use" (expect: outside-aou), or plain (expect: fail, a design finding
still recorded as expected). The comment gets the links of
``tla_prose_links`` (tla_domain), as a doc comment of a model.

The matrix has one row per invariant or property that a configuration file
names (INVARIANT(S), PROPERTY(IES)), in the order of their first use, and one
column per run. A cell is marked if the run checks the name: "✗" if the
run expects TLC to report a violation of it (the property that violates
names, and each probe of a run with expect: probes), else "✓". A run that
expects a violation stops at it, so its other marks only say that the run
checks them.
violates can name the definition behind an alias (K!X for Prop_X == K!X, as
TLC reports it); the matrix marks the alias. A name links to its definition
(:tla:def:) in the model of the folder that defines it, so the page must
render these models with tla:module-body.

.. tlc-results:: kernel/sem

The results of the runs of the folder (and of :module:), from the output
folder of a TLC run (``tlc_results_dir``: results.tsv and the log of each
run, written by run_tlc.sh). A table with one row per run: the verdict, the
result, the states, the depth, the time, and links to the traces. A run that
is not in results.tsv is "not run". Below the table, a dropdown for each
trace of the logs (the trace of a violation; for a run with probes, the trace
that reaches each probe): the first state with all variables, each later
state with the variables that change, and the end of a lasso. Without
``tlc_results_dir`` (or without its results.tsv) the directive says that the
build has no results. With :summary:, only the run and the counts of its
verdicts. The title of a step: the fields of a variable of
``tlc_trace_step`` ({variable: [field, ...]}) if the step changes it, else
the label of TLC.

The file is read with scripts/tla/mc_runs.py (``tlc_runs_scripts``, the
folder of mc_runs.py): the same schema and the same checks as the runner
run_tlc.sh. A relative path of ``tlc_runs_suite``, ``tlc_runs_scripts`` or
``tlc_results_dir`` is relative to the directory of conf.py.
"""

import importlib.util
import re
from datetime import datetime
from pathlib import Path

from docutils import nodes
from docutils.parsers.rst import directives
from docutils.statemachine import StringList
from sphinx.util import logging
from sphinx.util.docutils import SphinxDirective
from tla_domain import link_prose

logger = logging.getLogger(__name__)

# The keywords of a TLC configuration file. A keyword ends the list of the
# keyword before it.
_CFG_KEYWORDS = ("CONSTANT", "CONSTANTS", "INIT", "NEXT", "SPECIFICATION", "INVARIANT", "INVARIANTS",
                 "PROPERTY", "PROPERTIES", "CONSTRAINT", "CONSTRAINTS", "ACTION_CONSTRAINT",
                 "ACTION_CONSTRAINTS", "SYMMETRY", "VIEW", "CHECK_DEADLOCK", "POSTCONDITION", "ALIAS")
_CHECKS = ("INVARIANT", "INVARIANTS", "PROPERTY", "PROPERTIES")
# A definition at the start of a line: its name. An alias: Name == Inst!Name.
_DEFINITION = re.compile(r"^([A-Za-z_]\w*)\s*(?:\([^)]*\))?\s*==", re.M)
_ALIAS = re.compile(r"^([A-Za-z_]\w*)\s*==\s*([A-Za-z_]\w*(?:![A-Za-z_]\w*)+)\s*$", re.M)

CHECKED, VIOLATED = "✓", "✗"
# The comment of a sensitivity configuration: its own text, then this line
# and a copy of the comment of its base.
_BASE_COMMENT = "The comment of the base:"


def is_sensitivity(run):
    return "sensitivity" in run.tags

_MC_RUNS = None


def _mc_runs(scripts):
    """The module scripts/tla/mc_runs.py (loaded once, from its path)."""
    global _MC_RUNS
    if _MC_RUNS is None:
        path = Path(scripts) / "mc_runs.py"
        spec = importlib.util.spec_from_file_location("mc_runs", path)
        _MC_RUNS = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_MC_RUNS)
    return _MC_RUNS


def read_cfg(path):
    """(comment, checks) of a TLC configuration file: the text of its first
    comment lines (before the first keyword) and the names after INVARIANT(S)
    and PROPERTY(IES), in the order of the file."""
    comment, checks, section, started = [], [], None, False
    for line in Path(path).read_text().splitlines():
        stripped = line.strip()
        if not started and stripped.startswith("\\*"):
            comment.append(stripped[2:].strip())
            continue
        code = stripped.split("\\*", 1)[0].strip()
        if not code:
            continue
        started = True
        words = code.split()
        if words[0] in _CFG_KEYWORDS:
            section, words = words[0], words[1:]
        if section in _CHECKS:
            checks += [w for w in words if re.fullmatch(r"[A-Za-z_][\w!]*", w)]
    return " ".join(comment), checks


def plain_text(text):
    """Text of a configuration comment (plain text, not RST) as RST: the
    characters of inline markup escaped (a wildcard p7_* is no emphasis, a
    name_ before a space no reference)."""
    text = re.sub(r"([\\*`|])", r"\\\1", text)
    return re.sub(r"(?<=\w)_(?=\W|$)", r"\\_", text)


def read_models(folder):
    """(defined, aliases) of the models of a folder: the module that defines
    each name, and the alias of each instance name (K!X -> Prop_X)."""
    defined, aliases = {}, {}
    for path in sorted(Path(folder).glob("*.tla")):
        text = path.read_text()
        for name in _DEFINITION.findall(text):
            defined.setdefault(name, path.stem)
        for name, target in _ALIAS.findall(text):
            aliases.setdefault(target, name)
    return defined, aliases


def expected_text(run, name_ref):
    if run.expect == "pass":
        return "pass"
    if run.expect == "probes":
        return "each probe violated"
    if run.expect == "no-states":
        return "no initial state"
    if run.expect == "detected":
        return f"the fault detected: violation of {name_ref(run.violates)}"
    if run.expect == "outside-aou":
        return f"outside the assumption of use: violation of {name_ref(run.violates)}"
    return f"violation of {name_ref(run.violates)}"


class _RunsDirective(SphinxDirective):
    """The runs of the folder of the argument (and of :module:)."""

    required_arguments = 1
    option_spec = {"module": directives.unchanged}

    def load_runs(self):
        """(folder, runs), or None after a warning."""
        # A relative path is relative to the directory of conf.py.
        confdir = Path(self.env.app.confdir)
        suite = confdir / self.config.tlc_runs_suite
        folder = suite / self.arguments[0]
        mc_runs = _mc_runs(confdir / self.config.tlc_runs_scripts)
        path = folder / mc_runs.FILE
        self.env.note_dependency(str(path))
        try:
            runs = mc_runs.read_file(path, suite)
        except mc_runs.RunError as e:
            logger.warning("%s: %s", self.name, e, location=self.get_location())
            return None
        module = self.options.get("module")
        if module:
            runs = [r for r in runs if r.module == module]
            if not runs:
                logger.warning("%s: no run of %s in %s", self.name, module, path, location=self.get_location())
                return None
        return folder, runs

    def parse(self, lines, source):
        node = nodes.container(classes=[self.name])
        self.state.nested_parse(StringList(lines, source=str(source)), self.content_offset, node)
        return node.children


class TLCRuns(_RunsDirective):
    def run(self):
        loaded = self.load_runs()
        if loaded is None:
            return []
        folder, runs = loaded
        module = self.options.get("module")
        configs = folder / "configs" if (folder / "configs").is_dir() else folder
        defined, aliases = read_models(folder)
        for tla in folder.glob("*.tla"):
            self.env.note_dependency(str(tla))

        def name_ref(name):
            # A name of a model of the folder links to its definition; another
            # name (an instance name without an alias) stays a literal.
            name = aliases.get(name, name)
            if name in defined:
                return f":tla:def:`{name} <{defined[name]}!{name}>`"
            return f"``{name}``"

        def title(run):
            return run.config if module else run.id

        main, sensitivity, checks_of, checked = [], [], {}, {}
        for run in runs:
            cfg = configs / f"{run.module}_{run.config}.cfg"
            self.env.note_dependency(str(cfg))
            comment, checks = read_cfg(cfg)
            checks_of[run.config] = checks
            if is_sensitivity(run):
                # The comment of a sensitivity run ends with a copy of the
                # comment of its base.
                comment = comment.split(_BASE_COMMENT, 1)[0].strip()
            comment = link_prose(plain_text(comment), self.config.tla_prose_links)
            expected = expected_text(run, name_ref)
            counts = [f"{k} {run.fields[k]}" for k in ("states", "depth") if k in run.fields]
            if counts:
                expected += " (" + ", ".join(counts) + ")"
            if run.tags:
                expected += "; tags: " + ", ".join(run.tags)
            (sensitivity if is_sensitivity(run) else main).append((run, comment, expected))
            violated = aliases.get(run.violates, run.violates)
            for name in checks:
                mark = VIOLATED if run.expect == "probes" or name == violated else CHECKED
                checked.setdefault(name, {})[run.id] = mark

        lines = []
        if main:
            lines += [".. list-table::", "   :header-rows: 1", "   :widths: 15 60 25", "",
                      "   * - Run", "     - Configuration", "     - Expected"]
            for run, comment, expected in main:
                lines += [f"   * - ``{title(run)}``", f"     - {comment or '—'}", f"     - {expected}"]
            lines.append("")
        # The matrix: the main runs, and a sensitivity run whose checks are
        # not the checks of its base. In blocks of at most tlc_matrix_columns
        # runs, each block with the checks of its runs.
        columns = [r for r, _, _ in main] + [
            r for r, _, _ in sensitivity if set(checks_of[r.config]) != set(checks_of.get(r.base, ()))]
        # Blocks of equal width (37 runs and at most 12: 10, 10, 10, 7).
        blocks = -(-len(columns) // max(1, self.config.tlc_matrix_columns))
        width = -(-len(columns) // blocks) if columns else 1
        for start in range(0, len(columns), width):
            block = columns[start:start + width]
            lines += [".. list-table::", "   :header-rows: 1", "   :widths: auto", "   :class: tlc-matrix", "",
                      "   * - Checks"] + [f"     - ``{title(run)}``" for run in block]
            for name, marks in checked.items():
                if any(run.id in marks for run in block):
                    lines += [f"   * - {name_ref(name)}"] + [f"     - {marks.get(run.id, '')}" for run in block]
            lines.append("")
        if columns:
            lines += [f"{CHECKED}: the run checks it. "
                      f"{VIOLATED}: the run checks it and expects TLC to report its violation."
                      + (" A sensitivity run checks the properties of its base; the matrix shows it only "
                         "if it checks others." if sensitivity else ""), ""]
        if sensitivity:
            lines += [".. rubric:: Sensitivity runs", "",
                      "Each run changes only bounds of its base run (or adds a symmetry set) and expects "
                      "the result of its base. The runs are opt-in (tag ``sensitivity``).", "",
                      ".. list-table::", "   :header-rows: 1", "   :widths: 15 12 48 25", "",
                      "   * - Run", "     - Base", "     - Configuration", "     - Expected"]
            for run, comment, expected in sensitivity:
                lines += [f"   * - ``{title(run)}``", f"     - ``{run.base}``", f"     - {comment or '—'}",
                          f"     - {expected}"]
        return self.parse(lines, folder / "mc.yaml")


# The results of a TLC run (the output folder of run_tlc.sh).

# The start of a trace in a TLC log: the violated property, then the behavior.
_VIOLATED = re.compile(r"^Error: (?:Invariant|Action property|Temporal property) (\S+) (?:is|was) violated")
_BEHAVIOR = re.compile(r"^Error: The (?:behavior up to this point is|following behavior constitutes a counter-example):")
_STATE = re.compile(r"^State (\d+): (.*)$")
_BACK = re.compile(r"^Back to state (\d+)")
_VAR = re.compile(r"^(?:/\\ )?([A-Za-z_]\w*) = ")


class Trace:
    """A trace of a TLC log: the violated property, the states (number,
    label, [(variable, value)]) and the end of a lasso (the number of the
    state the behavior goes back to, "stutter", or None for a finite trace)."""

    def __init__(self, prop):
        self.prop, self.states, self.loop = prop, [], None


def read_traces(text):
    """The traces of a TLC log, in the order of the log. The log of a run
    with probes has one trace for each probe."""
    traces, prop, trace, state = [], None, None, None
    for line in text.splitlines():
        m = _VIOLATED.match(line)
        if m:
            prop = m.group(1)
            continue
        if _BEHAVIOR.match(line):
            trace, state = Trace(prop), None
            traces.append(trace)
            continue
        if trace is None:
            continue
        m = _STATE.match(line)
        if m:
            label = m.group(2).strip()
            if label.lower() == "stuttering":
                trace.loop = "stutter"
                trace, state = None, None
                continue
            state = (int(m.group(1)), label.strip("<>"), [])
            trace.states.append(state)
            continue
        m = _BACK.match(line)
        if m:
            trace.loop, trace, state = int(m.group(1)), None, None
            continue
        if not line.strip():
            state = None
            continue
        if state is None:
            trace = None        # the end of the trace (the statistics of TLC)
            continue
        m = _VAR.match(line)
        if m and line.startswith("/\\ ") or (m and not state[2]):
            state[2].append([m.group(1), line[m.end():]])
        elif state[2]:
            state[2][-1][1] += "\n" + line
    return traces


def read_results(folder):
    """{(module, config): row} of results.tsv in the output folder of
    run_tlc.sh (row: a dict of its columns)."""
    rows = Path(folder, "results.tsv").read_text().splitlines()
    head = rows[0].split("\t")
    out = {}
    for line in rows[1:]:
        row = dict(zip(head, line.split("\t")))
        out[(row["module"], row["config"])] = row
    return out


def _tlc_version(folder):
    for log in sorted(Path(folder).glob("*.log")):
        first = log.read_text(errors="replace").split("\n", 1)[0]
        if first.startswith("TLC2 Version "):
            return "TLC " + first.removeprefix("TLC2 Version ").strip()
    return None


def result_text(result):
    """The result of results.tsv as text."""
    if result.startswith("fail:"):
        return "violation of " + ", ".join(f"``{n}``" for n in result[5:].split(","))
    if result == "probes":
        return "each probe violated"
    if result.startswith("probes-not-reached:"):
        return "probes not reached: " + ", ".join(f"``{n}``" for n in result.split(":", 1)[1].split())
    if result == "no-states":
        return "no initial state"
    return f"``{result}``"


def record_fields(value):
    """{field: value} of a TLC record value "[ a |-> 1, b |-> <<2, 3>> ]",
    the values with their white space collapsed; {} if it is no record."""
    text = " ".join(value.split())
    if not (text.startswith("[") and text.endswith("]")) or "|->" not in text:
        return {}
    body, parts, depth, start, i = text[1:-1], [], 0, 0, 0
    while i < len(body):
        two = body[i:i + 2]
        if two == "<<":
            depth, i = depth + 1, i + 2
            continue
        if two == ">>":
            depth, i = depth - 1, i + 2
            continue
        c = body[i]
        if c in "[({":
            depth += 1
        elif c in "])}":
            depth -= 1
        elif c == '"':
            i = body.index('"', i + 1)
        elif c == "," and depth == 0:
            parts.append(body[start:i])
            start = i + 1
        i += 1
    parts.append(body[start:])
    out = {}
    for part in parts:
        name, sep, val = part.partition("|->")
        if sep:
            out[name.strip()] = val.strip()
    return out


# The value of an empty field: not shown in the title of a step (a string
# is shown without its quotes, so "none" is the string "none").
_EMPTY = ("<<>>", "{}", "", "none")


def step_title(action, values, changed, step):
    """The title of a step: the fields of a variable of ``step`` ({variable:
    [field, ...]}, the config tlc_trace_step) if the step changes it, else
    the label of TLC (the action)."""
    names = {n for n, _ in changed}
    for var, fields in (step or {}).items():
        if var in names:
            rec = {f: v[1:-1] if len(v) > 1 and v[0] == v[-1] == '"' else v
                   for f, v in record_fields(dict(values)[var]).items()}
            shown = [f"{f}: {rec[f]}" for f in fields if f in rec and rec[f] not in _EMPTY]
            if shown:
                return ", ".join(shown)
    return action


def trace_lines(trace, title, label, step=None):
    """The RST of a trace: a dropdown with one code block per state. The first
    state has all variables, a later state the variables that change. The
    title of a step: see step_title()."""
    lines = [f".. dropdown:: {title}", f"   :name: {label}", ""]
    before = {}
    for number, action, values in trace.states:
        changed = [(n, v) for n, v in values if before.get(n) != v]
        if number == 1:
            lines.append(f"   **State 1** (``{action}``)")
        else:
            lines.append(f"   **State {number}** (``{step_title(action, values, changed, step)}``): " +
                         ("the variables that change." if changed else "no variable changes."))
        before = dict(values)
        if changed:
            lines += ["", "   .. code-block:: tla", ""]
            for n, v in changed:
                for i, part in enumerate(f"/\\ {n} = {v}".split("\n")):
                    lines.append(f"      {part}")
        lines.append("")
    if trace.loop == "stutter":
        lines += [f"   Then stuttering: the behavior stays in state {len(trace.states)} forever.", ""]
    elif trace.loop is not None:
        lines += [f"   Then back to state {trace.loop}: the behavior repeats the states from "
                  f"{trace.loop} to {len(trace.states)} forever.", ""]
    return lines


class TLCResults(_RunsDirective):
    option_spec = {**_RunsDirective.option_spec, "summary": directives.flag}

    def run(self):
        loaded = self.load_runs()
        if loaded is None:
            return []
        folder, runs = loaded
        out = self.config.tlc_results_dir
        out = Path(self.env.app.confdir) / out if out else None
        if out is None or not (out / "results.tsv").is_file():
            if "summary" in self.options:
                return self.parse(["This build has no output of a TLC run (``SAFETY_TLC_OUT``)."], folder)
            return self.parse(["No results (no output of a TLC run in this build)."], folder)
        self.env.note_dependency(str(out / "results.tsv"))
        results = read_results(out)
        if "summary" in self.options:
            return self.summary(folder, runs, results, out)
        return self.table(runs, results, out)

    def summary(self, folder, runs, results, out):
        """The run (date, TLC version, output folder) and the counts of the
        verdicts of the runs."""
        version = _tlc_version(out)
        when = datetime.fromtimestamp((out / "results.tsv").stat().st_mtime).strftime("%Y-%m-%d %H:%M")
        rows = [results.get((r.module, r.config)) for r in runs]
        expected = sum(1 for r in rows if r and r["verdict"] == "as expected")
        unexpected = sum(1 for r in rows if r and r["verdict"] != "as expected")
        missing = sum(1 for r in rows if r is None)
        lines = ["The results of the TLC run of {}{} (the output folder ``{}`` of ``run_tlc.sh``): "
                 "{} run{}, {} as expected, {} unexpected, {} not run. A run that is not in this output "
                 "is \"not run\": the selection of the run left it out (for example the tags "
                 "``slow`` and ``sensitivity``).".format(
                     when, f", {version}" if version else "", out.name, len(runs),
                     "" if len(runs) == 1 else "s", expected,
                     f"**{unexpected}**" if unexpected else 0, missing)]
        return self.parse(lines, out / "results.tsv")

    def table(self, runs, results, out):
        """The tables of the results of the runs (the main runs, then the
        sensitivity runs) and the dropdowns of their traces."""
        head = [".. list-table::", "   :header-rows: 1", "   :widths: 20 22 28 9 7 7 7", "",
                "   * - Run", "     - Verdict", "     - Result", "     - States", "     - Depth",
                "     - Time (s)", "     - Traces"]
        main = [r for r in runs if not is_sensitivity(r)]
        sensitivity = [r for r in runs if is_sensitivity(r)]
        lines, dropdowns = [], []
        if main:
            lines += head + self.rows(main, results, out, dropdowns) + [""]
        if sensitivity:
            lines += [".. rubric:: Sensitivity runs", ""] + head + self.rows(sensitivity, results, out, dropdowns)
        if dropdowns:
            lines += ["", ".. rubric:: Traces", "",
                      "The trace of each violation, and of each probe the trace that reaches it. "
                      "The first state has all variables, each later state the variables that change.",
                      ""] + dropdowns
        return self.parse(lines, out / "results.tsv")

    def rows(self, runs, results, out, dropdowns):
        """The rows of the results of the runs; the dropdowns of their traces
        are appended to dropdowns."""
        lines = []
        module = self.options.get("module")
        for run in runs:
            name = run.config if module else run.id
            row = results.get((run.module, run.config))
            if row is None:
                lines += [f"   * - ``{name}``", "     - not run", "     - —", "     - —", "     - —",
                          "     - —", "     - —"]
                continue
            verdict = row["verdict"]
            verdict = "as expected" if verdict == "as expected" else f"**{verdict}**"
            log = out / f"{run.module}_{run.config}.log"
            traces = read_traces(log.read_text(errors="replace")) if log.is_file() else []
            if log.is_file():
                self.env.note_dependency(str(log))
            links = []
            for i, trace in enumerate(traces, 1):
                label = f"tlc-trace-{run.module}-{run.config}-{i}".lower()
                what = "reached" if run.expect == "probes" else "violated"
                title = f"{run.id}: ``{trace.prop}`` {what} ({len(trace.states)} states)"
                dropdowns += trace_lines(trace, title, label, self.config.tlc_trace_step)
                links.append(f":ref:`{i} <{label}>`")
            lines += [f"   * - ``{name}``", f"     - {verdict}", f"     - {result_text(row['result'])}",
                      f"     - {row['distinct']}", f"     - {row['depth']}", f"     - {row['seconds']}",
                      "     - " + (", ".join(links) or "—")]
        return lines


def setup(app):
    app.add_config_value("tlc_runs_suite", None, "env")
    app.add_config_value("tlc_runs_scripts", None, "env")
    app.add_config_value("tlc_results_dir", None, "env")
    app.add_config_value("tlc_trace_step", {}, "env", [dict])
    app.add_config_value("tlc_matrix_columns", 12, "env", [int])
    app.add_directive("tlc-runs", TLCRuns)
    app.add_directive("tlc-results", TLCResults)
    return {"version": "0.1", "parallel_read_safe": True, "parallel_write_safe": True}
