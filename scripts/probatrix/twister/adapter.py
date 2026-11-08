# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The adapter for the raw run of a twister experiment: a run folder -> <UTC>.run.json and <UTC>.twister.json.

The raw run folder is what run.py leaves (the file set is fixed, see RAW):

    job.json      the job: experiment, tree (name, rev, pin, dirty, local), repo (rev, dirty), start and end,
                  status (complete or incomplete), points [{id, axes}], only (a subset of the points), groups
                  [{root, dir, points, exit, seconds}]: one twister run for each root of the list
    subject.json  the subject record (tlaplus/subject.py: the git ids of the paths of the experiment at the
                  revision) and the commit of the Zephyr tree
    tools.json    the host, the SDK, the compiler, python: the versions that the run saw (recorded, not checked)
    twister/<root>/command.txt     the exact command line of the twister run, with its folder and environment
    twister/<root>/run.log         the output of twister
    twister/<root>/out/twister.json, twister.log, testplan.json, and the build.log and handler.log of each
                  test (run.py deletes the rest of the build folders: the binaries are big)

The files this module makes (formats twister-run/1 and twister-app-twister/1):

    run.json      made_by, run (identity, provenance, evidence), points (tree, point, axes, the log of each
                  repetition with its sha256: the twister.json of the group)
    twister.json  points: [{point, params, reps: [{rep, values}]}]. The values (see kind.VALUES) are what a
                  check reads.

The status of a test scenario is read from twister.json (testsuites[]: name, platform, path, status, testcases[]:
identifier, status). A point is matched by the scenario name, the platform and the end of the path. A point
that twister.json does not have has the status "missing". A test case passes if its status is "passed". A status
of the list (allow=) does not fail the check. A suite that has no test cases counts as one failed case unless
its own status is passed (or allowed); a suite that is passed and has no test case also counts as one failed
case: nothing ran.

The evidence rule (evidence_reasons): the safety repo was clean at the revision, the tree was at its pin and
clean and not a local tree, and the run completed. A failed test is not a reason: the failure is the result.
"""

import json
import posixpath
from pathlib import Path

from probatrix.core import seal, toolkind

APP = "twister"
RUN_FORMAT, APP_FORMAT = ("run", 1), ("app-twister", 1)
ADAPTER = "scripts/probatrix/twister/adapter.py"
RAW_TOP = ("job.json", "subject.json", "tools.json")
# The files that run.py keeps of a twister folder (by name, at any depth).
KEEP = ("twister.json", "twister.log", "testplan.json", "build.log", "handler.log", "device.log", "valgrind.log")
ROLES = ("evidence", "historical", "excluded")
COUNTED = ("passed", "failed", "error", "skipped", "filtered")
REASON_MAX = 200
NAMES_MAX = 10            # the most case names in bad_cases: a suite that did not build has all its cases bad


# ------------------------------------------------------------ twister.json
def load_twister(path):
    """The data of a twister.json, or None if the file is not there or is not JSON."""
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _norm(path):
    return posixpath.normpath(str(path).replace("\\", "/"))


def find_suite(doc, test):
    """The suite of twister.json (a dict) for a Test of the list, or None. Match: the scenario is the name or the
    end of the name (after a "/"), the platform is the platform or its start before "/", and the path ends with
    the path of the test."""
    want = "/" + test["path"].strip("/")
    for s in (doc or {}).get("testsuites", []):
        name, plat = str(s.get("name", "")), str(s.get("platform", ""))
        if name != test["scenario"] and not name.endswith("/" + test["scenario"]):
            continue
        if plat != test["platform"] and not plat.startswith(test["platform"] + "/"):
            continue
        if s.get("path") is not None and not ("/" + _norm(s["path"])).endswith(want):
            continue
        return s
    return None


def _float(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return 0.0


def _short(text):
    text = " ".join(str(text).split())
    return text if len(text) <= REASON_MAX else text[:REASON_MAX - 3] + "..."


def case_values(suite, allow=()):
    """The values of a suite: status, counts of the test cases by status, the number of failed checks (bad)
    and the sorted identifiers of the cases that fail the check (bad_cases, "-" for none, at most NAMES_MAX names
    and then ",+N more"), reason."""
    ok = {"passed", *allow}
    status = suite.get("status") or "none"
    cases = suite.get("testcases") or []
    counts = {s: 0 for s in COUNTED}
    counts["other"] = 0
    bad, reasons = [], []
    for c in cases:
        st = c.get("status") or "none"
        counts[st if st in COUNTED else "other"] += 1
        if st not in ok:
            bad.append(str(c.get("identifier", "?")))
            if c.get("reason"):
                reasons.append(c["reason"])
    if not cases:
        # no case ran: only a suite that is allowed to be skipped or filtered is fine
        if status not in {s for s in ok if s != "passed"}:
            bad.append(f"{suite.get('name', '?')}: no test case (suite {status})")
    elif status not in ok and not bad:
        bad.append(f"{suite.get('name', '?')}: suite {status}")
    reason = suite.get("reason") or (reasons[0] if reasons else "")
    names = sorted(bad)
    text = ",".join(names[:NAMES_MAX]) + (f",+{len(names) - NAMES_MAX} more" if len(names) > NAMES_MAX else "")
    return {"status": status, "cases": len(cases), **counts, "bad": len(bad),
            "bad_cases": text or "-", "reason": _short(reason) or "-"}


# ------------------------------------------------------------ the raw run
class Raw:
    """The files of a raw twister run, read."""

    def __init__(self, run_dir):
        self.dir = Path(run_dir)
        self.job = json.loads((self.dir / "job.json").read_text())
        self.subject = json.loads((self.dir / "subject.json").read_text())
        self.tools = json.loads((self.dir / "tools.json").read_text())
        self.tree = self.job["tree"]["name"]
        self.points = self.job["points"]                  # [{id, axes}]
        self.groups = {g["root"]: g for g in self.job.get("groups", [])}
        self._docs = {}

    def group_of(self, point):
        return self.groups.get(point["axes"]["root"])

    def twister_rel(self, root):
        """The path of the twister.json of a group, relative to the run folder, or None if there is none."""
        rel = f"twister/{root}/out/twister.json"
        return rel if (self.dir / rel).is_file() else None

    def doc(self, root):
        if root not in self._docs:
            rel = self.twister_rel(root)
            self._docs[root] = load_twister(self.dir / rel) if rel else None
        return self._docs[root]

    def log(self, point):
        """The log of a point for run.json: the twister.json of its group, else the run.log, else None."""
        root = point["axes"]["root"]
        rel = self.twister_rel(root) or f"twister/{root}/run.log"
        return rel if (self.dir / rel).is_file() else None


# ------------------------------------------------------------ the evidence rule and the role
def evidence_reasons(job, tools=None):
    """Why a run is not evidence: a list of texts, empty for an evidence run. The safety repo is clean at the
    revision, the tree is at its pin and clean and is not a local tree, and the run completed."""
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
    return reasons


def evidence_of(raw):
    """(evidence, reasons) of a raw run."""
    reasons = evidence_reasons(raw.job, raw.tools)
    return not reasons, reasons


def assign_role(record, current, reasons, lines=None):
    """(role, reason or None) of a run: the subject-tree rule of core/toolkind.py (a run is an evidence run if its
    subject tree and its tool tree are the trees of the design, it is an evidence run by the rule above, and it has
    all the points of the design; any other run is "historical"; a run on a local tree is "excluded")."""
    return toolkind.assign_role(record, current, reasons, lines)


# ------------------------------------------------------------ values
def values_of(raw, point, evidence):
    """The values of one point (see kind.VALUES)."""
    allow = tuple(point.get("allow", ()))
    v = {"evidence": evidence}
    group = raw.group_of(point)
    if group is not None:
        v["exit"] = int(group.get("exit", -1))
    doc = raw.doc(point["axes"]["root"])
    env = (doc or {}).get("environment") or {}
    v["zephyr_version"] = str(env.get("zephyr_version") or "-")
    v["toolchain"] = str(env.get("toolchain") or "-")
    suite = find_suite(doc, point["axes"])
    if suite is None:
        why = "no twister.json" if doc is None else "no such suite in twister.json"
        v.update(status="missing", cases=0, **{s: 0 for s in COUNTED}, other=0, bad=1,
                 bad_cases=f"{point['axes']['scenario']}: {why}", reason=why, build_time=0.0, execution_time=0.0)
        return v
    v.update(case_values(suite, allow))
    v["build_time"], v["execution_time"] = _float(suite.get("build_time")), _float(suite.get("execution_time"))
    return v


# ------------------------------------------------------------ the derived files
def run_json(run_dir, run_id, digest, made_by, experiment_file=None):
    """The data of <UTC>.run.json (the arguments are those of Kind.run_json)."""
    from probatrix.twister import kind
    raw = Raw(run_dir)
    ev, reasons = evidence_of(raw)
    files = seal.files(run_dir)
    points = []
    for p in raw.points:
        log = raw.log(p)
        points.append({"tree": raw.tree, "point": p["id"], "axes": p["axes"],
                       "reps": [{"rep": 1, "log": log if log in files else None, "log_sha256": files.get(log)}]})
    job, tools = raw.job, raw.tools
    run = {"id": run_id, "digest": digest, "experiment": run_id.split("/")[0], "app": APP,
           "tree": raw.tree, "tree_state": job["tree"], "revision": job["repo"]["rev"],
           "safety_rev": job["repo"]["rev"], "only": bool(job.get("only")),
           "host": tools.get("host", {}).get("node"), "started": job.get("started"),
           "finished": job.get("finished"), "status": job.get("status"),
           "sdk": tools.get("sdk"), "gcc": tools.get("gcc"),
           "groups": [{k: g.get(k) for k in ("root", "exit", "seconds")} for g in raw.groups.values()],
           "evidence": ev, "not_evidence_reasons": reasons, "subject": raw.subject}
    if experiment_file is not None and Path(experiment_file).is_file():
        run["experiment_sha256"] = seal.file_sha256(experiment_file)
    return {"format": kind.KIND.format_id(*RUN_FORMAT), "made_by": made_by, "run": run, "points": points}


def app_json(run_dir, app, run_id, digest, made_by):
    """The data of <UTC>.twister.json (the arguments are those of Kind.app_json)."""
    from probatrix.twister import kind
    raw = Raw(run_dir)
    ev, reasons = evidence_of(raw)
    points = [{"point": p["id"], "params": {}, "reps": [{"rep": 1, "values": values_of(raw, p, ev)}]}
              for p in raw.points]
    return {"format": kind.KIND.format_id(*APP_FORMAT), "made_by": {**made_by, "adapter": ADAPTER},
            "run": {"id": run_id, "digest": digest}, "app": app, "tree": raw.tree,
            "evidence": ev, "not_evidence_reasons": reasons, "points": points}
