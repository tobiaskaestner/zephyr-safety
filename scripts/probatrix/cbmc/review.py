# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The review record of the CBMC step predicate (decision D38).

A CBMC run is evidence only if a person reviewed the step predicate against the action, at the content of the
run. The record is the file REVIEW_FILE: a list of entries. Each entry has `reviewer`, `date`, `actions`, `files`
(the repo path of each bound file, with its git blob id) and optionally `notes`. An entry is true for a run if
its `files` map equals the blob ids of the bound files at the revision of the run.

The adapter never runs git (the rule of tlaplus/tlc.py). The runner records the facts into subject.json, before
the seal, under the key "review":

    {"file": REVIEW_FILE, "blobs": {bound path: blob id or null}, "entries": [parsed entries] or null}

`blobs` are the ids of the bound files at the revision of the run. `entries` is the parsed content of the file at
that revision (null: the file does not exist there). The adapter compares them with `reasons()`. This form has two
advantages: the comparison is a pure function of the sealed record, and a later change of the review file does
not change the old run (a new review makes new runs evidence, never old ones).

    facts(rev, repo)        the dict above, from git (the runner)
    reasons(subject)        why the review does not cover the run: a list of texts, empty if it does
    differing(a, b)         the bound paths whose ids differ between two maps
    blobs_yaml(blobs)       the `files:` lines of a new entry, for the reviewer to paste
"""

import json
import subprocess
from pathlib import Path

import yaml

REVIEW_FILE = "tests/kernel/unit/sem/cbmc/review.yaml"
# The files that a review covers: the predicate, the harness and the modules of the action.
BOUND = (
    "tests/kernel/unit/common/include/ksem_step_pred.h",
    "tests/kernel/unit/sem/cbmc/ksem_harness.c",
    "spec/tla/kernel/KSem.tla",
    "spec/tla/kernel/Waitable.tla",
    "spec/tla/kernel/Scheduler.tla",
    # Best, the order of the waiters: Scheduler!WakeFirst wakes WQ!Best (row G3 of the review).
    "spec/tla/kernel/WaitQueue.tla",
)
KEY = "review"
NOT_REVIEWED = "the predicate is not reviewed at this version"


def _git(repo, *args):
    r = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout


def blobs(rev, repo):
    """{bound path: blob id at rev, or None if the path does not exist there}."""
    out = {}
    for p in BOUND:
        r = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{rev}:{p}"], cwd=repo,
                           capture_output=True, text=True)
        out[p] = r.stdout.strip() if r.returncode == 0 else None
    return out


def parse(text):
    """The entries of a review file text (a list of dicts). ValueError if the file has another form."""
    data = yaml.safe_load(text) or {}
    entries = data.get("entries", []) if isinstance(data, dict) else None
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        raise ValueError(f"{REVIEW_FILE}: the top key must be 'entries', a list of mappings")
    return json.loads(json.dumps(entries, default=str))     # dates become texts


def facts(rev, repo):
    """The record of the review facts for subject.json (see the module text)."""
    repo = Path(repo)
    r = subprocess.run(["git", "show", f"{rev}:{REVIEW_FILE}"], cwd=repo, capture_output=True, text=True)
    return {"file": REVIEW_FILE, "blobs": blobs(rev, repo), "entries": parse(r.stdout) if r.returncode == 0 else None}


def differing(a, b, bound=BOUND):
    """The bound paths whose ids differ between the maps a and b (a missing path differs)."""
    return [p for p in bound if a.get(p) != b.get(p) or a.get(p) is None]


def valid(entry):
    """True if the entry names a reviewer and a date (the other keys are for the reader)."""
    return all(isinstance(entry.get(k), str) and entry[k].strip() for k in ("reviewer", "date")) \
        and isinstance(entry.get("files"), dict)


def reasons(subject):
    """Why no review covers the run: a list of texts, empty if an entry of the review file at the revision of
    the run has the blob ids of the bound files at that revision. subject: the subject.json record."""
    rev = (subject or {}).get(KEY)
    if not isinstance(rev, dict) or "blobs" not in rev or "entries" not in rev:
        return [f"{NOT_REVIEWED}: the run has no record of the review facts (a run made before D38)"]
    have = rev["blobs"]
    # The bound paths of the record: the review file and the blob ids are of the same revision, also for a run
    # made before a move of the bound files (spec/tla/objects and spec/tla/lib until 2026-11-06).
    bound = list(have) or list(BOUND)
    if any(have.get(p) is None for p in bound):
        gone = [p for p in bound if have.get(p) is None]
        return [f"{NOT_REVIEWED}: bound files missing at the revision of the run: {', '.join(gone)}"]
    entries = [e for e in (rev["entries"] or []) if isinstance(e, dict) and valid(e)]
    if any(e["files"] == {p: have[p] for p in bound} for e in entries):
        return []
    if not entries:
        return [f"{NOT_REVIEWED}: no review"]
    newest = entries[-1]
    diff = differing(newest["files"], have, bound)
    return [f"{NOT_REVIEWED}: differs from the newest review ({newest['reviewer']}, {newest['date']}) in "
            + ", ".join(diff)]


def blobs_yaml(ids, indent="      "):
    """The `files:` mapping of a new entry as YAML lines."""
    return "\n".join(f"{indent}{p}: {ids[p]}" for p in BOUND)


def cmd_review_hashes(args):
    """study.py cbmc review-hashes [--rev REV|worktree] [--check]: print the blob ids for a new entry; with --check, tell
    which bound file differs from the newest entry of the review file at REV (exit 1 if any)."""
    from probatrix.core import config
    repo = config.project().repo
    rev = args.rev
    if rev == "worktree":     # the files as they are on disk, for a review before the commit
        ids = {}
        for p in BOUND:
            f = Path(repo) / p
            ids[p] = _git(repo, "hash-object", str(f)).strip() if f.is_file() else None
        rf = Path(repo) / REVIEW_FILE
        entries = parse(rf.read_text()) if rf.is_file() else None
    else:
        ids = blobs(rev, repo)
        r = subprocess.run(["git", "show", f"{rev}:{REVIEW_FILE}"], cwd=repo, capture_output=True, text=True)
        entries = parse(r.stdout) if r.returncode == 0 else None
    if not args.check:
        print("    files:")
        print(blobs_yaml(ids))
        return 0
    got = reasons({KEY: {"file": REVIEW_FILE, "blobs": ids, "entries": entries}})
    print("reviewed" if not got else got[0])
    return 1 if got else 0
