# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The shared parts of the kinds that run a tool on a pinned tree (tlaplus, twister, cbmc).

These kinds have the same folder walk of a campaign, the same instance folders, the same run list entry and the same
rule for the role of a run (the subject-tree rule). Each kind keeps what only it has: the plan, the pre-flight check,
the command of its run.py and the values of its points.

    resolve, experiments_of     the study path and the experiments below a study or experiment folder
    save, locked                instance.json of an instance folder, and the flock for a read-change-write of it
    ensure_instances            the instance folders from the top down to a study
    run_of_campaign             the run that a campaign added for an experiment
    Post                        the results build after each run of a campaign
    assign_role                 the subject-tree rule
    add_run                     add a run to the run list of an instance folder
"""

import contextlib
import fcntl
import shlex
import sys
from pathlib import Path

from probatrix.core import campaign as engine
from probatrix.core import config, jsonout, layout, seal
from probatrix.core.campaign import CampaignError
from probatrix.core.design import repo_rel, repo_rev


def study_py():
    return config.project().repo / "scripts" / "probatrix" / "study.py"


# ------------------------------------------------------------ the folder walk of a campaign
def resolve(folder, design):
    """(study path, experiment name or None) of a folder of the design."""
    folder = Path(folder).resolve()
    exp = None
    if folder.name.startswith(layout.EXPERIMENT_PREFIX):
        exp = folder.name[len(layout.EXPERIMENT_PREFIX):]
        folder = folder.parent
    root = design.root.resolve()
    if folder != root and root not in folder.parents:
        raise CampaignError(f"{folder} is not a study or experiment folder of the design {root}")
    path = "/".join(p[len(layout.STUDY_PREFIX):] for p in folder.relative_to(root).parts)
    design.study(path)
    return path, exp


def experiments_of(design, path):
    """[(study path, experiment)] of a study and its sub-studies, in the order of the design."""
    st = design.study(path)
    out = [(path, e) for e in st.experiments]
    out += [(path, i["experiment"]) for i in st.imports if i.get("mode") == "rerun"]
    for sub in st.data.get("substudies") or []:
        out += experiments_of(design, f"{path}/{sub}" if path else sub)
    return out


# ------------------------------------------------------------ instance folders
def save(folder, data):
    return jsonout.write(Path(folder) / "instance.json", data)


def locked(folder):
    """An flock on the instance folder for a read-change-write of instance.json."""

    @contextlib.contextmanager
    def lock():
        f = open(Path(folder) / ".instance.lock", "a")
        try:
            fcntl.flock(f, fcntl.LOCK_EX)
            yield
        finally:
            f.close()
    return lock()


def ensure_instances(design, results, study_path, fmt):
    """Make the instance folders (instance.json, format fmt) from the top down to the study. Return the folder of
    the study."""
    results = Path(results)
    top = results.name
    names = [n for n in study_path.split("/") if n]
    folder, spath, ipath = results, "", ""
    chain = [(folder, spath, ipath)]
    for n in names:
        spath = f"{spath}/{n}" if spath else n
        ipath = f"{ipath}/{n}" if ipath else n
        folder = folder / (layout.STUDY_PREFIX + n)
        chain.append((folder, spath, ipath))
    rev, _ = repo_rev()
    for folder, spath, ipath in chain:
        folder.mkdir(parents=True, exist_ok=True)
        if not (folder / "instance.json").exists():
            st = design.study(spath)
            save(folder, {"format": fmt, "instance": f"{top}/{ipath}" if ipath else top,
                          "design": {"folder": repo_rel(st.folder), "safety_rev": rev, "files": st.files()},
                          "runs": [], "references": [], "substudies": [], "manual_verdicts": [], "notes": []})
    for f in layout.instance_folders(results):
        subs = sorted(layout.load_instance(c)["instance"] for c in f.iterdir()
                      if c.is_dir() and (c / "instance.json").is_file())
        data = layout.load_instance(f)
        if subs != data["substudies"]:
            data["substudies"] = subs
            save(f, data)
    return chain[-1][0]


# ------------------------------------------------------------ campaigns
def run_of_campaign(lab, e, cid):
    """The id of a run of the experiment e that the campaign cid added to its instance after e started, or None."""
    if not e.get("instance"):
        return None
    folder = lab.results / e["instance"]
    if not (folder / "instance.json").is_file():
        return None
    started = (e.get("started") or "")[:19].replace("-", "").replace(":", "")
    for r in layout.load_instance(folder).get("runs", []):
        exp, utc = r["id"].split("/")
        if r.get("campaign") == cid and exp == e["experiment"] and utc[:15] >= started[:15]:
            return r["id"]
    return None


class Post(engine.Post):
    """The results build after each run: study.py analysis build, then html."""

    def command(self):
        return " && ".join(shlex.join([sys.executable, str(study_py()), "analysis", step, str(self.root)])
                           for step in ("build", "html"))


# ------------------------------------------------------------ runs
def assign_role(record, current, reasons, lines=None):
    """(role, reason or None) of a run: the subject-tree rule. record: the subject record of the run, current: the
    subject record of the design (tlaplus/subject.py record). A run is an evidence run if its subject tree and its
    tool tree are the trees of the design, it is an evidence run by the rule of its kind (reasons: the reasons
    against it), and its points are the points of the design. Any other run is "historical", with the reasons. A
    run on a local tree is "excluded"."""
    why = []
    if record["subject_tree"] != current["subject_tree"]:
        why.append(f"the subject tree differs from the design at {current['revision'][:9]}")
    if record["tool_tree"] != current["tool_tree"]:
        why.append(f"the tool tree differs from the design at {current['revision'][:9]}")
    if reasons:
        why.append("not an evidence run: " + "; ".join(reasons))
    if lines is not None and lines.get("missing"):
        why.append(f"{len(lines['missing'])} points of the design that the run lacks")
    if any(r.startswith("a local tree") for r in reasons):
        return "excluded", "; ".join(why)
    return ("historical", "; ".join(why)) if why else ("evidence", None)


def add_run(folder, run_dir, role="evidence", reason=None, campaign=None, tree=None):
    """Add the run to the run list of the instance folder; return the run id."""
    run_id = layout.run_id_of(run_dir)
    entry = {"id": run_id, "digest": seal.digest(run_dir), "role": role}
    if reason:
        entry["reason"] = reason
    if campaign:
        entry["campaign"] = campaign
    if tree:
        entry["tree"] = tree
    with locked(folder):
        data = layout.load_instance(folder)
        if any(r["id"] == run_id for r in data["runs"]):
            raise ValueError(f"{run_id} is already in the run list")
        data["runs"].append(entry)
        save(folder, data)
    return run_id
