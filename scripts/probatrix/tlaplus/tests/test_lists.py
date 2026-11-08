# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The list parser (lists.py), the reader of the mc.yaml files, and the comparison with the bash parser in
scripts/tla/run_tlc.sh.

The comparison is not a copy of the rules: the test cuts the real lines out of run_tlc.sh (the function mb, the
variables SELECT and the loop `while read -r module config expected rest ... done < "$listfile"`), runs them in
bash on each real list (for the mc.yaml files: on the lines of mc_runs.py, which run_tlc.sh reads) and compares
the fields. If run_tlc.sh changes its layout so that the cut fails, the test fails (it does not skip).
"""

import re
import shutil
import subprocess
import sys

import pytest

from probatrix.core import config
from probatrix.tlaplus import lists

REPO = config.project().repo
TLA = REPO / "spec" / "tla"
RUN_TLC = REPO / "scripts" / "tla" / "run_tlc.sh"
MC_RUNS = REPO / "scripts" / "tla" / "mc_runs.py"
# The list files of the other tools (repo paths).
LISTS = ["spec/tla/verification/apalache/expected.txt", "spec/tla/verification/trace/expected.txt"]
# The suites of run_tlc.sh (folders of mc.yaml files) and their sets.
SUITES = [("spec/tla/verification/mc", ()), ("spec/tla/verification/mc", ("sensitivity",)),
          ("scripts/tla/selftest", ())]

needs_bash = pytest.mark.skipif(shutil.which("bash") is None, reason="no bash")


def bash_parser(drop_key_check=False):
    """The text of a bash script that parses $1 with the loop of run_tlc.sh and prints one line for each
    selected line: module, config, expected, rest (separated by tabs)."""
    src = RUN_TLC.read_text()
    mb = re.search(r"^mb\(\) \{.*?^\}\n", src, re.S | re.M)
    loop = re.search(r'^SELECT=\("\$@"\).*?^done < "\$listfile"\n', src, re.S | re.M)
    assert mb and loop, "run_tlc.sh has another layout: update the cut of the parser"
    text = loop.group(0)
    if drop_key_check:
        text, n = re.subn(r"^\tfor kv in \$rest; do\n.*?^\tdone\n", "", text, flags=re.S | re.M)
        assert n == 1, "run_tlc.sh has another key check: update the cut"
    return ("set -u\nlistfile=$1\nshift\n" + mb.group(0) + text +
            'for i in "${!L_MOD[@]}"; do\n'
            "\tprintf '%s\\t%s\\t%s\\t%s\\n' \"${L_MOD[$i]}\" \"${L_CFG[$i]}\" \"${L_EXP[$i]}\" \"${L_REST[$i]}\"\n"
            "done\n")


def run_bash(path, drop_key_check=False):
    r = subprocess.run(["bash", "-c", bash_parser(drop_key_check), "bash", str(path)],
                       capture_output=True, text=True)
    rows = [ln.split("\t", 3) for ln in r.stdout.splitlines()]
    return r.returncode, [(m, c, e, rest.split()) for m, c, e, rest in rows], r.stderr


def as_tuples(lines):
    return [(ln.module, ln.name, ln.expected, [f"{k}={v}" for k, v in ln.fields.items()]) for ln in lines]


def mc_lines(suite, tags, tmp_path):
    """The lines that run_tlc.sh reads for a suite and a set (the output of mc_runs.py lines), as a file."""
    r = subprocess.run([sys.executable, str(MC_RUNS), "lines", str(REPO / suite), *(f"--tag={t}" for t in tags)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    path = tmp_path / "runs.txt"
    path.write_text(r.stdout)
    return path


def test_every_list_of_the_repo_is_in_the_comparison():
    found = {p.relative_to(REPO).as_posix()
             for d in (TLA / "verification", REPO / "scripts" / "tla") for p in d.glob("*/expected.txt")}
    assert found == set(LISTS)
    suites = {s for s, _ in SUITES}
    for p in (*TLA.rglob("mc.yaml"), *(REPO / "scripts").rglob("mc.yaml")):
        rel = p.relative_to(REPO).as_posix()
        assert any(rel.startswith(s + "/") for s in suites), f"{rel} is in no suite of the comparison"


@needs_bash
@pytest.mark.parametrize("suite, tags", SUITES)
def test_the_reader_gives_the_fields_of_the_bash_parser(suite, tags, tmp_path):
    """The runs that run_tlc.sh reads: same lines, same fields, and the bash loop accepts the keys."""
    status, bash, err = run_bash(mc_lines(suite, tags, tmp_path))
    assert status == 0, err
    got = as_tuples(lists.read_runs(REPO / suite, tags, repo=REPO))
    assert got == bash and len(got) > 10


@needs_bash
@pytest.mark.parametrize("name", LISTS)
def test_the_parser_gives_the_fields_of_the_bash_parser_without_the_key_check(name):
    """The lists of the other tools: the loop of the script without its check of the keys (each tool has its keys)."""
    status, bash, err = run_bash(REPO / name, drop_key_check=True)
    assert status == 0, err
    keys = lists.APALACHE_KEYS if "/apalache/" in name else {}
    got = as_tuples(lists.read(REPO / name, keys))
    assert got == bash and len(got) > 10


@needs_bash
def test_run_tlc_rejects_the_keys_of_apalache_and_so_does_the_tlc_parser():
    path = TLA / "verification" / "apalache" / "expected.txt"
    status, _, err = run_bash(path)
    assert status == 2 and "unknown field" in err
    with pytest.raises(lists.ListError, match="unknown field"):
        lists.read(path, lists.TLC_KEYS)


LOG = """TLC2 Version 2026.10.20.183001 (rev: d2e1472)
Starting... (2026-11-06 16:45:52)
Computing initial states...
Finished computing initial states: 162 distinct states generated at 2026-11-06 16:45:52.
Finished computing initial states: 3 states generated, with 1 of them distinct at 2026-11-06 18:04:19.
Progress(3) at 2026-11-06 16:45:55: 41,266 states generated (41,266 s/min), 3,148 distinct states found (3,148 ds/min), 2,413 states left on queue.
Checking temporal properties for the current state space with 3148 total distinct states at (2026-11-06 16:45:55)
Checking temporal properties for the complete state space with 278,133 total distinct states at (2026-11-06 17:10:00)
Error: Invariant Inv_X is violated.
Error: The behavior up to this point is:
State 1: <Initial predicate>
Model checking completed. No error has been found.
"""


@needs_bash
@pytest.mark.parametrize("want, percent", [("556266", " (0 % of the recorded 556266)"), ("", "")])
def test_the_progress_lines_of_run_tlc(want, percent):
    """The function progress of run_tlc.sh (TLC_PROGRESS=1) on the lines of a TLC log: short lines with the label."""
    src = RUN_TLC.read_text()
    fn = re.search(r"^progress\(\) \{.*?^\}\n", src, re.S | re.M)
    assert fn, "run_tlc.sh has another layout: update the cut of progress"
    r = subprocess.run(["bash", "-c", fn.group(0) + 'progress "M:c" "$1"', "bash", want], input=LOG,
                       capture_output=True, text=True)
    assert r.stdout.splitlines() == [
        "[M:c] TLC started", "[M:c] initial states: 162 distinct states",
        "[M:c] initial states: 3 states generated, with 1 of them distinct",
        f"[M:c] 16:45:55: 3,148 distinct states{percent}, 2,413 on the queue",
        "[M:c] checks the temporal properties", "[M:c] Invariant Inv_X is violated.", "[M:c] completed"]


@needs_bash
def test_the_progress_lines_have_colors_with_the_codes_of_the_script():
    src = RUN_TLC.read_text()
    fn = re.search(r"^progress\(\) \{.*?^\}\n", src, re.S | re.M)
    codes = "C_OK=$'\\e[32m' C_WARN=$'\\e[33m' C_DIM=$'\\e[2m' C_OFF=$'\\e[0m'\n"
    r = subprocess.run(["bash", "-c", codes + fn.group(0) + 'progress "M:c" "" 36'], input=LOG,
                       capture_output=True, text=True)
    label = "\x1b[36m[M:c]\x1b[0m"
    lines = r.stdout.splitlines()
    assert lines[0] == f"{label} TLC started" and lines[-1] == f"{label} \x1b[32mcompleted\x1b[0m"
    assert f"{label} \x1b[2m16:45:55:\x1b[0m 3,148" in r.stdout
    assert f"{label} \x1b[33mInvariant Inv_X is violated.\x1b[0m" in lines


def test_the_real_counts():
    """The counts that the notes name: 73 model runs, 61 sensitivity runs, 13 selftest runs, 158 traces."""
    mc = TLA / "verification" / "mc"
    assert len(lists.read_runs(mc, repo=REPO)) == 73
    assert len(lists.read_runs(mc, ["sensitivity"], repo=REPO)) == 61
    assert len(lists.read_runs(REPO / "scripts" / "tla" / "selftest", repo=REPO)) == 13
    assert len(lists.read(TLA / "verification" / "trace" / "expected.txt", {})) == 158


def test_the_runs_of_a_folder(tmp_path):
    """--folder selects the files in a folder and below it, in the order of the paths."""
    mc = TLA / "verification" / "mc"
    r = subprocess.run([sys.executable, str(MC_RUNS), "lines", str(mc), "--folder", "kernel/sem"],
                       capture_output=True, text=True)
    assert r.returncode == 0 and {ln.split()[0] for ln in r.stdout.splitlines()} == {
        "MCKSemTest", "MCKSem", "MCKSemReach", "MCKSemMutants"}
    r = subprocess.run([sys.executable, str(MC_RUNS), "folders", str(mc)], capture_output=True, text=True)
    assert r.stdout.split() == ["arch/arm", "kernel/scheduler", "kernel/sem", "kernel/timeout", "kernel/waitqueue"]


def suite(tmp_path, text, extra=None, cfgs=None):
    """A suite folder with one model folder m/ (M.tla, configs/M_<c>.cfg for each c of cfgs, default: the configs
    of the runs of M in the text) and m/mc.yaml."""
    m = tmp_path / "m"
    (m / "configs").mkdir(parents=True)
    (m / "M.tla").write_text("---- MODULE M ----\n====\n")
    if cfgs is None:
        cfgs = re.findall(r"^  M:(\w+):", text, re.M)
    for c in cfgs:
        (m / "configs" / f"M_{c}.cfg").write_text("")
    (m / "mc.yaml").write_text(text)
    for path, content in (extra or {}).items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(content)
    return tmp_path


def test_a_file_of_the_reader(tmp_path):
    s = suite(tmp_path, "runs:\n  M:a:\n    expect: fail\n    violates: Inv\n    trace: 3\n    states: 7\n"
                        "  M:b:\n    expect: pass\n    tags: [sensitivity]\n    base: a\n")
    got = lists.read_runs(s, repo=REPO)
    assert [(g.id, g.expected, g.fields) for g in got] == [("M:a", "fail:Inv", {"states": "7", "trace": "3"})]
    assert [g.id for g in lists.read_runs(s, ["sensitivity"], repo=REPO)] == ["M:b"]


@pytest.mark.parametrize("text, extra, cfgs, message", [
    ("runs:\n  M:a:\n    expect: pass\n  M:a:\n    expect: pass\n", None, None, "given twice"),
    ("runs:\n  M:a:\n    expect: fail\n", None, None, "'violates' is a required property"),
    ("runs:\n  M:a:\n    expect: pass\n    violates: X\n", None, None, "should not be valid"),
    ("runs:\n  M:a:\n    expect: pass\n    states: x\n", None, None, "is not of type 'integer'"),
    ("runs:\n  M:a:\n    expect: pass\n    nokey: 1\n", None, None, "Additional properties"),
    ("runs:\n  M:a:\n    expect: pass\n    heap: 2\n", None, None, "is not of type 'string'"),
    ("runs:\n  M:b:\n    expect: pass\n    tags: [sensitivity]\n", None, None, "'base' is a required property"),
    ("runs:\n  M:b:\n    expect: pass\n    tags: [sensitivity]\n    base: a\n", None, None, "the base M:a is not a run"),
    ("runs:\n  N:a:\n    expect: pass\n", None, None, "no model N.tla"),
    ("runs:\n  M:c:\n    expect: pass\n", None, ["a"], "no configuration"),
    ("runs:\n  M:a:\n    expect: pass\n",
     {"n/M.tla": "", "n/configs/M_a.cfg": "", "n/mc.yaml": "runs:\n  M:a:\n    expect: pass\n"}, None, "is also in"),
    ("runs:\n  M:a:\n    expect: pass\n", None, ["a", "b"], "the configuration M_b.cfg has no run M:b"),
    ("runs:\n  M:a:\n    expect: pass\n    tags: [Slow]\n", None, None, "does not match"),
    ("runs:\n  M:a:\n    expect: pass\n    tags: [slow, slow]\n", None, None, "non-unique elements"),
    ("runs:\n  M:a:\n    expect: pass\n    tags: slow\n", None, None, "is not of type 'array'"),
])
def test_errors_of_the_reader(tmp_path, text, extra, cfgs, message):
    with pytest.raises(lists.ListError, match=message):
        lists.read_runs(suite(tmp_path, text, extra, cfgs), repo=REPO)


def test_the_tags_select_runs_and_the_line_has_no_tags(tmp_path):
    """--tag keeps the runs with one of the tags, --exclude-tag leaves them out. The tags are not in the line form,
    so run_tlc.sh and probatrix do not see them."""
    mc = TLA / "verification" / "mc"

    def lines(*args):
        r = subprocess.run([sys.executable, str(MC_RUNS), "lines", str(mc), *args], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
        return r.stdout.splitlines()
    every, slow, rest = lines(), lines("--tag", "slow"), lines("--exclude-tag", "slow")
    assert len(slow) == 10 and sorted(slow + rest) == sorted(every) and "MCScheduler default " in " ".join(slow)
    assert not any("tags" in ln for ln in every)
    assert lines("--tag", "nope") == []
    s = suite(tmp_path, "runs:\n  M:a:\n    expect: pass\n    tags: [x, y]\n  M:b:\n    expect: pass\n")
    assert [g.fields for g in lists.read_runs(s, repo=REPO)] == [{}, {}]


def test_the_variant_of_a_module():
    variant = lists._mc_runs(REPO).variant
    assert [variant(m) for m in ("MCKSem", "MCKSemTest", "MCKSemMutants", "MCSchedulerReach", "MCKSemGen",
                                 "MCTest", "KSem")] == ["", "Test", "Mutants", "Reach", "Gen", "", None]


def test_list_name():
    mc = {"tool": "tlc", "list": "spec/tla/verification/mc"}
    assert lists.list_name(mc) == "mc"
    assert lists.list_name({**mc, "tags": ["sensitivity"]}) == "mc+sensitivity"
    assert lists.list_name({**mc, "tags": ["b", "a"], "exclude_tags": ["slow"]}) == "mc+a,b-slow"
    assert lists.list_name({"tool": "traces", "list": "spec/tla/verification/trace/expected.txt"}) == "expected"


def test_comments_blank_lines_and_fields():
    got = lists.parse("# comment\n\n   # indented comment\nMod cfg pass\n  Mod2   c2  fail:Inv  states=12\tdepth=3  \n",
                      lists.TLC_KEYS)
    assert [(g.id, g.expected, g.fields, g.lineno) for g in got] == [
        ("Mod:cfg", "pass", {}, 4), ("Mod2:c2", "fail:Inv", {"states": "12", "depth": "3"}, 5)]
    assert lists.parse("") == []


@pytest.mark.parametrize("text, message", [
    ("Mod cfg\n", "2 fields"),
    ("Mod cfg pass extra\n", "not <key>=<value>"),
    ("Mod cfg pass nokey=1\n", "unknown field nokey=1"),
    ("Mod cfg pass states=x\n", "bad value in states=x"),
    ("Mod cfg pass states=1 states=2\n", "given twice"),
    ("Mod cfg pass heap=2\n", "bad value in heap=2"),
    ("Mod cfg pass # comment\n", "not <key>=<value>"),
    ("Mod cfg pass\nMod cfg fail:X\n", "also on line 1"),
    ("Mod cfg pass", "no newline"),
])
def test_errors(text, message):
    with pytest.raises(lists.ListError, match=message):
        lists.parse(text, lists.TLC_KEYS)


def test_the_keys_of_the_tools():
    assert lists.parse("M c pass depth=10 traces=5 seed=-3 heap=1g\n", lists.SIMULATE_KEYS)[0].fields == {
        "depth": "10", "traces": "5", "seed": "-3", "heap": "1g"}
    with pytest.raises(lists.ListError, match="unknown field states=1"):
        lists.parse("M c pass states=1\n", lists.SIMULATE_KEYS)       # a simulation has no counts to check
    assert lists.parse("M c pass lasso=stutter trace=4\n", lists.TLC_KEYS)[0].fields["lasso"] == "stutter"
    assert lists.parse("M c pass anything=goes\n", None)[0].fields == {"anything": "goes"}


@needs_bash
def test_where_the_parsers_differ(tmp_path):
    """The three places where this parser is stricter than the script (see the module text of lists.py)."""
    def both(text, keys=lists.TLC_KEYS):
        p = tmp_path / "l.txt"
        p.write_text(text)
        status, bash, _ = run_bash(p)
        try:
            return status, bash, as_tuples(lists.read(p, keys))
        except lists.ListError as e:
            return status, bash, str(e)
    # 1. fewer than three fields: the script lets the line through with empty fields
    status, bash, py = both("Mod cfg\n")
    assert status == 0 and bash == [("Mod", "cfg", "", [])] and "2 fields" in py
    # 2. a number that only starts with a digit
    status, bash, py = both("Mod cfg pass states=12x\n")
    assert status == 0 and bash[0][3] == ["states=12x"] and "bad value" in py
    # 3. a last line without a newline: the script skips it, without a message
    status, bash, py = both("Mod cfg pass\nMod2 cfg pass")
    assert status == 0 and [b[0] for b in bash] == ["Mod"] and "no newline" in py
