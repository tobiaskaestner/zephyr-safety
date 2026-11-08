# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The subject of a run: which files its result depends on, and where the code of the run is kept.

An experiment names its `subject` (the models and the list file) and its `tools` (the runner, the pin of
the jar, the selftest) as repo paths. The subject tree of a run is the git object id of each path at the
revision of the run: `git rev-parse <rev>:<path>`. Two runs have the same subject tree if each path has the
same object id. A run on another revision counts for the experiment if its subject tree is the tree of the
current design (the revision itself does not matter: a commit that changes other files leaves the
trees as they are). This is the same idea as the firmware hash of the benchmarks.

The importer and the runner write the record of a run as the file `subject.json` into the run folder, before
the seal (the adapter tlc.py reads it; it never runs git). The record also holds the pin of the TLC jar of that
revision, which the evidence rule needs.

    excluded(path, patterns)         True if a file path is left out by one of the subject_exclude patterns
    subject_tree(rev, paths, repo)   {path: object id} of the subject paths at rev (exclude=: see tree)
    tool_tree(rev, paths, repo)      the same for the tool paths
    digest(tree)                     one sha256 over a tree (for a short comparison; a missing path counts as "-")
    record(rev, experiment, repo)    the dict of subject.json
    ref(experiment, utc)             refs/tlaplus/run/<experiment>/<UTC>
    pin(repo, rev, experiment, utc)  make that ref point to rev (keeps the commit alive)
"""

import fnmatch
import hashlib
import json
import subprocess
from pathlib import Path

from probatrix.core import config, layout, runner

FILE = "subject.json"
# The pin of the TLC jar (the sha256 that run_tlc.sh and the lab job check). The first path that exists at the
# revision: scripts/tla since the move of the tools, spec/tla/tools before it (records of old revisions).
JAR_PINS = ("scripts/tla/tla2tools.sha256", "spec/tla/tools/tla2tools.sha256")


class SubjectError(Exception):
    """A subject path that does not exist at the revision, or a git error."""


def _git(repo, *args):
    r = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    if r.returncode != 0:
        raise SubjectError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout


def _repo(repo):
    return config.project().repo if repo is None else Path(repo)


def excluded(path, patterns):
    """True if the file path is left out: it equals a pattern, lies below a pattern (a folder), or matches a
    pattern as a glob (fnmatch; `*` also matches `/`)."""
    return any(path == q or path.startswith(q.rstrip("/") + "/") or fnmatch.fnmatchcase(path, q) for q in patterns)


def _filtered_id(repo, rev, p, patterns):
    """The id of a subject path without the excluded files: "x-" + sha256 over the lines "<mode> <blob id> <file>"
    of the files below p that no pattern excludes. A path without an excluded file has the plain git id."""
    lines = _git(repo, "ls-tree", "-r", "-z", rev, "--", p).split("\0")
    keep = []
    for ln in lines:
        meta, _, name = ln.partition("\t")
        if name and not excluded(name, patterns):
            mode, _, oid = meta.split()
            keep.append(f"{mode} {oid} {name}\n")
    return "x-" + hashlib.sha256("".join(sorted(keep)).encode()).hexdigest()


def tree(rev, paths, repo=None, missing_ok=False, exclude=()):
    """{path: object id} for each path at rev (a tree id for a folder, a blob id for a file). A path that does
    not exist at rev is an error, or with missing_ok the object id None (the importer: an old run, made before the
    path existed, has a tree that differs from every current tree).
    exclude: patterns (subject_exclude) for files that do not count. A path with at least one such file at rev gets
    the id "x-<sha256>" over the other files (see _filtered_id); a path without such a file keeps the git id."""
    repo = _repo(repo)
    out = {}
    for p in paths:
        try:
            out[p] = _git(repo, "rev-parse", "--verify", "--quiet", f"{rev}:{p}").strip()
            if exclude and any(excluded(n, exclude) for n in
                               _git(repo, "ls-tree", "-r", "--name-only", rev, "--", p).splitlines()):
                out[p] = _filtered_id(repo, rev, p, exclude)
        except SubjectError:
            if not missing_ok:
                raise SubjectError(f"{p} does not exist at the revision {rev}") from None
            out[p] = None
    return out


subject_tree = tree
tool_tree = tree


def digest(t):
    """"sha256:" + the sha256 over the lines "<path> <object id>" of the tree, sorted by path."""
    text = "".join(f"{p} {oid or '-'}\n" for p, oid in sorted(t.items()))
    return "sha256:" + hashlib.sha256(text.encode()).hexdigest()


def blob(rev, path, repo=None):
    """The text of a file at rev."""
    return _git(_repo(repo), "show", f"{rev}:{path}")


def record(rev, experiment, repo=None, missing_ok=False):
    """The content of subject.json for a run of the experiment (the dict of experiment.yaml) at rev.
    missing_ok: a path that does not exist at rev gets the object id None (see tree)."""
    repo = _repo(repo)
    full = _git(repo, "rev-parse", "--verify", f"{rev}^{{commit}}").strip()
    exclude = list(experiment.get("subject_exclude", []))
    subj = subject_tree(full, experiment["subject"], repo, missing_ok, exclude)
    tools = tool_tree(full, experiment["tools"], repo, missing_ok)
    pin = None
    for path in JAR_PINS:
        try:
            pin = blob(full, path, repo).split()[0]
            break
        except (SubjectError, IndexError):
            continue
    return {"revision": full, "subject": subj, "tools": tools, "subject_tree": digest(subj),
            "tool_tree": digest(tools), "jar_pin": pin, "subject_exclude": exclude}


def role_now(tree, folder, entry):
    """(role, reason) of a run of a run list at analysis time, for the kinds that write subject.json (tlaplus,
    cbmc, twister). The role at import (entry["role"]) is not changed. An excluded run stays excluded. Any other
    run is "historical" if its subject tree or its tool tree differs from the trees of the design at the analysed
    commit (the HEAD of the repo: tree.made_by["safety_rev"]), with the files that differ. Else it keeps its role
    and reason (an import role "historical" is not promoted: its reasons can also be the evidence rule or the
    lines of the run). A run without subject.json, or of an experiment that the design lacks, keeps its role."""
    role, reason = entry["role"], entry.get("reason")
    if role == "excluded":
        return role, reason
    run_dir = Path(folder) / layout.run_folder(entry["id"])
    exp = tree.design.run_experiment(entry["id"])
    if not (run_dir / FILE).is_file() or exp not in tree.design.experiments:
        return role, reason
    rec = json.loads((run_dir / FILE).read_text())
    rev = tree.made_by["safety_rev"]
    if not rev:                      # the repo is not a git repo: no commit of the design to compare with
        return role, reason
    if (exp, rev) not in tree.records:
        tree.records[(exp, rev)] = record(rev, tree.design.experiment(exp).data, None, missing_ok=True)
    cur = tree.records[(exp, rev)]
    why = []
    for key, what in (("subject", "subject"), ("tools", "tool")):
        if rec.get(f"{what}_tree") != cur[f"{what}_tree"]:
            diff = sorted(p for p in {*rec.get(key, {}), *cur[key]} if rec.get(key, {}).get(p) != cur[key].get(p))
            why.append(f"the {what} tree differs from the design at {cur['revision'][:9]}: " + ", ".join(diff))
    if why:
        return "historical", "; ".join(why)
    return role, reason


def ref(experiment, utc):
    """The git ref that keeps the commit of a run: refs/tlaplus/run/<experiment>/<UTC> (never pushed)."""
    from probatrix.tlaplus import kind
    return kind.KIND.ref("run", experiment, utc)


def pin(repo, rev, experiment, utc):
    """Make the ref of the run point to rev. Return the ref."""
    from probatrix.tlaplus import kind
    return runner.pin_run(kind.KIND, _repo(repo), rev, experiment, utc)
