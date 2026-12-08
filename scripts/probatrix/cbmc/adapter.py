# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The adapter for the raw run of a CBMC experiment: a run folder -> <UTC>.run.json and <UTC>.cbmc.json.

The raw run folder is what run.py leaves (the file set is fixed, see RAW):

    job.json      the job: experiment, mode, tree (name, rev, pin, dirty, local), repo (rev, dirty), start and
                  end, status (complete or incomplete), points [{id, axes}], only (a subset of the points)
    subject.json  the subject record (core/subject.py: the git ids of the paths of the experiment at the
                  revision) and the Zephyr source: commit and blob of kernel/sem.c
    tools.json    cbmc, goto-cc, host, SDK, python: the versions that the run saw (recorded, not checked)
    twister/command.txt      the twister command of the build that ran CBMC (mode step and reach, mutants)
    twister/run.log          the output of twister
    points/<id>/cbmc.json    the result of CBMC (--json-ui; mode step and reach). The values are read from it.
    points/<id>/cbmc.txt     the plain log of the same CBMC run
    points/<id>/run.log      the output of mutants.py (mode mutants)
    points/<id>/result.json  the exit status, the time, the expected values of the line, and for a mutant
                             the verdict of mutants.py
    points/<id>/sem.c        the changed sem.c of a mutant

The files this module makes (formats cbmc-run/1 and cbmc-app-cbmc/1):

    run.json  made_by, run (identity, provenance, evidence), points (tree = the Zephyr tree, point, axes, the log
              of each repetition with its sha256)
    cbmc.json points: [{point, params, reps: [{rep, values}]}]. The values (see kind.VALUES) are what a check reads.
              A failed set is a text: the ids (a probe: its message) sorted, joined with commas, "-" for none.

The evidence rule (evidence_reasons): the safety repo was clean at the revision, the tree was at its pin and
clean and not a local tree, the run completed, and a person reviewed the step predicate at the content of the run
(D38; review.py). The CBMC version is recorded, not checked (it is the
version of the package of the host). The role rule (assign_role) is the rule of the importer of tlaplus.
"""

import json
import re
from pathlib import Path

from probatrix.cbmc import lists, review
from probatrix.core import seal, toolkind

APP = "cbmc"
RUN_FORMAT, APP_FORMAT = ("run", 1), ("app-cbmc", 1)
ADAPTER = "scripts/probatrix/cbmc/adapter.py"
# The raw file set of a run (paths relative to the run folder; <id> is a point id).
RAW_TOP = ("job.json", "subject.json", "tools.json")
RAW_POINT = ("cbmc.json", "cbmc.txt", "run.log", "result.json", "sem.c")
RAW_TWISTER = ("twister/command.txt", "twister/run.log")
ROLES = ("evidence", "historical", "excluded")

PROBE = "Reach: "


# ------------------------------------------------------------ cbmc.json and cbmc.txt
FAIL = re.compile(r"^\[([^\]]+)\] (?:line [0-9]+ )?(.*): FAILURE$")
SUCCESS = re.compile(r": SUCCESS$")


def parse_cbmc_text(text):
    """The same outcome as parse_cbmc() from a plain cbmc.txt. The runs before 2026-11-02 (run.sh) have no
    cbmc.json; the adapter still reads them."""
    failed, probes, ok, done = set(), set(), 0, False
    for line in text.splitlines():
        m = FAIL.match(line)
        if m:
            pid, message = m.groups()
            (probes.add(message) if message.startswith(PROBE) else failed.add(pid))
        elif SUCCESS.search(line):
            ok += 1
        elif line.startswith("VERIFICATION "):
            done = True
    return {"failed": sorted(failed), "probes": sorted(probes), "success": ok, "done": done}


def parse_cbmc(text):
    """The outcome of a cbmc.json (cbmc --json-ui): {failed: sorted ids of the failed properties without the
    probes, probes: sorted messages of the failed probes, success: number of properties that hold, done: True if
    CBMC printed a verification status}. A probe fails on purpose: it proves that a path is reachable."""
    failed, probes, ok, done = set(), set(), 0, False
    try:
        items = json.loads(text)
    except ValueError:
        items = []
    for item in items if isinstance(items, list) else []:
        if "cProverStatus" in item:
            done = True
        for r in item.get("result", []):
            if r.get("status") == "FAILURE":
                message = r.get("description", "")
                (probes.add(message) if message.startswith(PROBE) else failed.add(r["property"]))
            elif r.get("status") == "SUCCESS":
                ok += 1
    return {"failed": sorted(failed), "probes": sorted(probes), "success": ok, "done": done}


# ------------------------------------------------------------ the raw run
class Raw:
    """The files of a raw CBMC run, read."""

    def __init__(self, run_dir):
        self.dir = Path(run_dir)
        self.job = json.loads((self.dir / "job.json").read_text())
        self.subject = json.loads((self.dir / "subject.json").read_text())
        self.tools = json.loads((self.dir / "tools.json").read_text())
        self.mode = self.job["mode"]
        self.tree = self.job["tree"]["name"]
        self.points = self.job["points"]                  # [{id, axes}]

    def file(self, pid, name):
        """The path of a file of a point, relative to the run folder, or None if the run has no such file."""
        rel = f"points/{pid}/{name}"
        return rel if (self.dir / rel).is_file() else None

    def result(self, pid):
        rel = self.file(pid, "result.json")
        return json.loads((self.dir / rel).read_text()) if rel else None

    def cbmc(self, pid):
        rel = self.file(pid, "cbmc.json")
        if rel:
            return parse_cbmc((self.dir / rel).read_text(errors="replace"))
        rel = self.file(pid, "cbmc.txt")                  # a run of run.sh: only the plain log
        return parse_cbmc_text((self.dir / rel).read_text(errors="replace")) if rel else None

    def log(self, pid):
        """The log of a point for run.json: cbmc.txt (the plain log of the run), else run.log, else None."""
        return self.file(pid, "cbmc.txt") or self.file(pid, "run.log")


# ------------------------------------------------------------ the evidence rule and the role
def evidence_reasons(job, tools=None, subject=None):
    """Why a run is not evidence: a list of texts, empty for an evidence run. The rule of the pilot: the safety
    repo is clean at the revision, the tree is at its pin and clean and is not a local tree, and the run
    completed, and a person reviewed the step predicate at the content of the run (D38, review.py: the facts are in
    the subject record; a run without them is not evidence). The version of CBMC is not checked."""
    reasons = []
    repo, tree = job.get("repo") or {}, job.get("tree") or {}
    if not repo.get("rev"):
        reasons.append("the revision of the safety repo is not known")
    elif repo.get("dirty"):
        reasons.append("the safety repo was not clean")
    if tree.get("local"):
        reasons.append("a local tree, not the pinned tree")
    elif not tree.get("rev") or tree.get("rev") != tree.get("pin"):
        reasons.append("the tree was not at its pin")
    if tree.get("dirty"):
        reasons.append("the tree was not clean")
    if job.get("status") != "complete":
        reasons.append("the run did not complete")
    reasons += review.reasons(subject)
    return reasons


def evidence_of(raw):
    """(evidence, reasons) of a raw run."""
    reasons = evidence_reasons(raw.job, raw.tools, raw.subject)
    return not reasons, reasons


# the role of a run: the subject-tree rule of core/toolkind.py
assign_role = toolkind.assign_role


# ------------------------------------------------------------ values
def values_of(raw, point, evidence):
    """The values of one point (see the module text)."""
    pid = point["id"]
    res = raw.result(pid) or {}
    v = {"evidence": evidence}
    if "exit" in res:
        v["exit"] = int(res["exit"])
    if "seconds" in res:
        v["seconds"] = float(res["seconds"])
    if raw.mode == "mutants":
        v.update(verdict=res.get("verdict", "error"), expected=res.get("expected", "-"))
        for k in ("killed_in", "configs"):
            if k in res:
                v[k] = int(res[k])
        return v
    out = raw.cbmc(pid)
    if out is None or not out["done"]:
        v.update(verdict="error", failed="-", expected=lists.failed_text(res.get("expected_failed", [])))
        return v
    want = res.get("expected_failed", [])
    # exit: 0 if exactly the expected properties fail (in reach mode also the probes), else 1; the status of CBMC
    # if it is not 0 or 10 (the rule of the old run.sh). The verdict stays here: the build only makes results.
    if "cbmc_exit" in res:           # a run of the twister build; a run of run.sh has the exit value in the result
        status = int(res["cbmc_exit"])
        exact = set(out["failed"]) == set(want) and (raw.mode != "reach" or set(out["probes"]) == set(res.get("expected_probes", [])))
        v["exit"] = status if status not in (0, 10) else (0 if exact else 1)
    v.update(verdict="fail" if out["failed"] else "pass", failed=lists.failed_text(out["failed"]),
             expected=lists.failed_text(want), failures=len(out["failed"]), properties=out["success"])
    if raw.mode == "reach":
        probes, expected = set(out["probes"]), set(res.get("expected_probes", []))
        v.update(probes_reached=len(probes), probes_expected=len(expected),
                 probes_missing=len(expected - probes), probes_extra=len(probes - expected),
                 missing=lists.failed_text(expected - probes), extra=lists.failed_text(probes - expected))
    return v


# ------------------------------------------------------------ the derived files
def run_json(run_dir, run_id, digest, made_by, experiment_file=None):
    """The data of <UTC>.run.json (the arguments are those of Kind.run_json)."""
    from probatrix.cbmc import kind
    raw = Raw(run_dir)
    ev, reasons = evidence_of(raw)
    files = seal.files(run_dir)
    points = []
    for p in raw.points:
        log = raw.log(p["id"])
        points.append({"tree": raw.tree, "point": p["id"], "axes": p["axes"],
                       "reps": [{"rep": 1, "log": log if log in files else None, "log_sha256": files.get(log)}]})
    job, tools = raw.job, raw.tools
    run = {"id": run_id, "digest": digest, "experiment": run_id.split("/")[0], "app": APP, "mode": raw.mode,
           "tree": raw.tree, "tree_state": job["tree"], "revision": job["repo"]["rev"],
           "safety_rev": job["repo"]["rev"], "only": bool(job.get("only")),
           "host": tools.get("host", {}).get("node"), "started": job.get("started"),
           "finished": job.get("finished"), "status": job.get("status"),
           "cbmc": tools.get("cbmc"), "goto_cc": tools.get("goto-cc"), "sdk": tools.get("sdk"),
           "evidence": ev, "not_evidence_reasons": reasons, "subject": raw.subject}
    if experiment_file is not None and Path(experiment_file).is_file():
        run["experiment_sha256"] = seal.file_sha256(experiment_file)
    return {"format": kind.KIND.format_id(*RUN_FORMAT), "made_by": made_by, "run": run, "points": points}


def app_json(run_dir, app, run_id, digest, made_by):
    """The data of <UTC>.cbmc.json (the arguments are those of Kind.app_json)."""
    from probatrix.cbmc import kind
    raw = Raw(run_dir)
    ev, reasons = evidence_of(raw)
    points = [{"point": p["id"], "params": {}, "reps": [{"rep": 1, "values": values_of(raw, p, ev)}]}
              for p in raw.points]
    return {"format": kind.KIND.format_id(*APP_FORMAT), "made_by": {**made_by, "adapter": ADAPTER},
            "run": {"id": run_id, "digest": digest}, "app": app, "mode": raw.mode, "tree": raw.tree,
            "evidence": ev, "not_evidence_reasons": reasons, "points": points}
