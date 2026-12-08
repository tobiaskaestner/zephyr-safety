# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""Campaigns of the kind cbmc: run the experiments below a study folder on one pinned tree in a lab space.

    study.py cbmc campaign check FOLDER --tree T       the pre-flight check
    study.py cbmc campaign run FOLDER --tree T         check, then run each experiment and add each run to its instance
    study.py cbmc campaign resume ID                   run the experiments of a campaign that are not done
    study.py campaign status [ID]                      the record of a campaign (a record of any kind)

FOLDER is a study or experiment folder of the design root of the kind (validation/formal/kernel-cbmc). The experiments
of a study come in the order of its study.yaml, then those of its sub-studies, depth first. An experiment whose trees
do not include T is skipped with a note (for example an experiment whose patterns do not match the sem.c of T).

The engine (record, resume, order, results build) is core/campaign.py; the folder walk, the instance folders and the
results build after each run are core/toolkind.py. This module gives the engine what only this kind has: the plan,
the pre-flight check (lint, tools, tree, SDK) and the command of run.py. A campaign takes no resource lock: CBMC runs one at a time inside a campaign, and a CBMC campaign can run
while a latency campaign measures (the measurement is on the board). The record is <lab>/.lab/campaigns/<id>.json
(format cbmc-campaign/1).

After each run, a background process (low priority) builds the results tree (study.py analysis build and html).
"""

import shutil
import sys

from probatrix.benchmarks import trees
from probatrix.benchmarks.studylib import lab as labmod
from probatrix.benchmarks.studylib import lint as lintmod
from probatrix.cbmc import kind as kindmod
from probatrix.cbmc import review
from probatrix.core import campaign as engine
from probatrix.core import config, toolkind
from probatrix.core.campaign import FAILED, PLANNED, RUNNING, SKIPPED, CampaignError
from probatrix.core.design import Design, repo_rel

FORMAT = "cbmc-instance/1"
ERRORS = (labmod.LabError, trees.TreeError)


def root_path():
    """The design root of the kind cbmc."""
    for r in config.project().roots:
        if r.kind == kindmod.KIND.name:
            return r.path
    raise CampaignError("the Project has no design root of the kind cbmc")


def run_py():
    return config.project().repo / "scripts" / "probatrix" / "cbmc" / "run.py"


# ------------------------------------------------------------ plan
resolve = toolkind.resolve
experiments_of = toolkind.experiments_of


def plan(folder, tree, only=None, skip=None, design=None):
    """The experiments of a campaign: [{experiment, study, design, tree, state, ...}]."""
    design = design or Design(root_path())
    path, one = resolve(folder, design)
    one = design.canonical(one) if one else one
    only = [design.canonical(x) for x in only] if only else only
    skip = [design.canonical(x) for x in skip] if skip else skip
    items = [(p, e) for p, e in experiments_of(design, path) if one is None or e == one]
    if one is not None and not items:
        raise CampaignError(f"experiment {one} is not an experiment of the study {path}")
    out = []
    for p, e in items:
        if only and e not in only:
            continue
        ex = design.experiment(e)
        item = {"experiment": e, "study": p, "design": repo_rel(ex.folder / "experiment.yaml"), "tree": tree,
                "state": PLANNED}
        if skip and e in skip:
            item.update(state=SKIPPED, note="--skip")
        elif tree not in ex.data["trees"]:
            item.update(state=SKIPPED, note=f"the experiment runs on {', '.join(ex.data['trees'])}, not on {tree}")
        out.append(item)
    if not any(i["state"] == PLANNED for i in out):
        raise CampaignError("no experiments to run")
    return out


# ------------------------------------------------------------ instance folders
save = toolkind.save


def ensure_instances(design, results, study_path, fmt=FORMAT):
    """The instance folders of the kind cbmc (toolkind.ensure_instances)."""
    return toolkind.ensure_instances(design, results, study_path, fmt)


# ------------------------------------------------------------ pre-flight check
def preflight(lab, items, design, hwcheck=True, warn_as_error=False, log=print, locked=False):
    """The pre-flight check: [(status, what, text)] with status ok / warn / fail."""
    out = []

    def add(status, what, text=""):
        out.append((status, what, text))
        log(f"  {status:4} {what}{': ' + text if text else ''}")

    todo = [e for e in items if e["state"] in (PLANNED, FAILED, RUNNING)]
    rev, dirty = trees.repo_state(config.project().repo)
    add("fail" if dirty else "ok", "design repo", f"{config.project().repo} at {rev[:12]}" + (" is dirty" if dirty else ""))
    problems = lintmod.lint(root=root_path())
    mine = list({str(p): p for e in todo
                 for p in lintmod.lint_for_experiment(config.project().repo / e["design"], problems)}.values())
    errors = [p for p in mine if p.severity == lintmod.ERROR]
    if errors:
        add("fail", "lint", f"{len(errors)} errors, first: {errors[0]}")
    elif mine:
        add("fail" if warn_as_error else "warn", "lint", f"{len(mine)} warnings (study.py design lint)")
    else:
        add("ok", "lint")
    for tool in ("cbmc", "goto-cc"):
        add("ok" if shutil.which(tool) else "fail", tool, shutil.which(tool) or "is not installed")
    cfg = trees.load(lab=lab)
    try:
        add("ok", "zephyr sdk", str(trees.check_toolchain(cfg)))
    except trees.TreeError as e:
        add("fail", "zephyr sdk", str(e))
    for t in sorted({e["tree"] for e in todo}):
        try:
            if t not in cfg["trees"]:
                raise trees.TreeError(f"unknown tree '{t}'")
            trees.check_tree(cfg, t, ["zephyr"])
            add("ok", f"tree {t}")
        except trees.TreeError as e:
            add("fail", f"tree {t}", str(e).splitlines()[0])
    free = shutil.disk_usage(lab.results if lab.results.exists() else lab.folder).free
    add("ok" if free > 2**30 else "fail", "disk", f"{free / 2**30:.0f} GiB free")
    return out


run_of_campaign = toolkind.run_of_campaign
Post = toolkind.Post            # the results build after each run: study.py analysis build, then html


class CbmcHooks(engine.Hooks):
    """The hooks of the engine for the kind cbmc: no resource lock."""

    kind = kindmod.KIND
    resource = None

    def preflight(self, lab, items, design, hwcheck, warn_as_error, log, locked):
        return preflight(lab, items, design, hwcheck=hwcheck, warn_as_error=warn_as_error, log=log, locked=locked)

    def run_of_campaign(self, lab, e, cid):
        return run_of_campaign(lab, e, cid)

    def ensure_instance(self, lab, design, e, log):
        return ensure_instances(design, lab.results / design.top.name, e["study"])

    def run_command(self, rec, e, folder, warn_as_error):
        d = rec.data
        cmd = [sys.executable, run_py(), config.project().repo / e["design"], "--out", folder, "--tree", e["tree"],
               "--campaign", rec.id, "--role", d.get("role", "evidence"),
               *(["--reason", d["reason"]] if d.get("reason") else [])]
        if warn_as_error:
            cmd.append("--warn-as-error")
        return cmd

    def post(self, rec, root):
        return Post(rec, root)


# ------------------------------------------------------------ commands
def cmd_check(args):
    lab = labmod.require()
    design = Design(root_path())
    items = plan(args.folder, args.tree, args.only, args.skip, design)
    res = preflight(lab, items, design, warn_as_error=args.warn_as_error)
    bad = [r for r in res if r[0] == "fail"]
    print(f"{len(bad)} checks failed" if bad else "the pre-flight check passed")
    return 1 if bad else 0


def cmd_run(args):
    lab = labmod.require()
    design = Design(root_path())
    items = plan(args.folder, args.tree, args.only, args.skip, design)
    rec = engine.new_record(lab, args.folder, None, items, ["study.py", *sys.argv[1:]], CbmcHooks(),
                            role=args.role, reason=args.reason, extra={"tree": args.tree})
    print(f"campaign {rec.id}: {sum(e['state'] == PLANNED for e in items)} experiments, record {rec.path}")
    return 1 if engine.run_campaign(rec, CbmcHooks(), design=design, warn_as_error=args.warn_as_error) else 0


def cmd_resume(args):
    lab = labmod.require()
    rec = engine.Record(lab, args.id)
    if rec.data is None:
        raise CampaignError(f"no campaign {args.id} in {lab.campaigns}")
    return 1 if engine.run_campaign(rec, CbmcHooks(), design=Design(root_path()),
                                    warn_as_error=args.warn_as_error) else 0


def add_cbmc(sub):
    """Add the command cbmc to the subparsers sub."""
    cbmc = sub.add_parser("cbmc", help="CBMC checks: campaigns on a pinned tree").add_subparsers(
        dest="cbmc_cmd", required=True)
    camp = cbmc.add_parser("campaign", help="run the experiments below a folder").add_subparsers(
        dest="campaign_cmd", required=True)
    for name, func, text in (("check", cmd_check, "the pre-flight check"),
                             ("run", cmd_run, "check, then run each experiment and add each run to its instance")):
        s = camp.add_parser(name, help=text)
        s.add_argument("folder", metavar="FOLDER", help="a study or experiment folder of validation/formal/kernel-cbmc")
        s.add_argument("--tree", required=True, help="the pinned tree (validation/trees/<tree>.yml)")
        s.add_argument("--only", nargs="+", metavar="EXP", help="only these experiments")
        s.add_argument("--skip", nargs="+", metavar="EXP", help="skip these experiments")
        s.add_argument("--warn-as-error", action="store_true", help="a lint warning fails the check")
        if name == "run":
            s.add_argument("--role", default="evidence", choices=("evidence", "excluded"),
                           help="the role of the runs (default evidence; the others need --reason)")
            s.add_argument("--reason", help="the reason of a role other than evidence")
            s.set_defaults(func=cmd_run)
        else:
            s.set_defaults(func=cmd_check)
    s = cbmc.add_parser("review-hashes", help="the blob ids of the files that a review of the predicate covers (D38)")
    s.add_argument("--rev", default="HEAD", help="a revision, or 'worktree' for the files on disk (default HEAD)")
    s.add_argument("--check", action="store_true",
                   help="say if the newest entry of review.yaml covers these files, else which file differs")
    s.set_defaults(func=review.cmd_review_hashes)
    s = camp.add_parser("resume", help="run the experiments of a campaign that are not done")
    s.add_argument("id", metavar="ID")
    s.add_argument("--warn-as-error", action="store_true")
    s.set_defaults(func=cmd_resume)


COMMANDS = {"cbmc": add_cbmc}
