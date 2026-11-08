# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""Campaigns of the kind tlaplus: run the experiments below a study folder in a lab space (TLC model checks, trace check).

    study.py tlaplus campaign check FOLDER          the pre-flight check
    study.py tlaplus campaign run FOLDER            check, then run each experiment and add each run to its instance
    study.py tlaplus campaign resume ID             run the experiments of a campaign that are not done
    study.py campaign status [ID]                   the record of a campaign (a record of any kind)

FOLDER is a study or experiment folder of the design root of the kind (validation/formal/kernel-spec). The experiments
of a study come in the order of its study.yaml, then those of its sub-studies, depth first (a study that runs an
experiment again, mode rerun, runs it into its own instance).

The engine (record, resume, order, results build) is core/campaign.py; the folder walk and the results build after
each run are core/toolkind.py. This module gives the engine what only this kind has: the plan, the pre-flight check
(lint, jar archive, JDK) and the command of run.py. Unlike the campaigns of the other kinds, a TLC campaign takes a
resource lock of the lab space (<lab>/.lab/locks/tlc-host.lock): TLC uses much memory (the heaps of 6 processes), so
two TLC campaigns never overlap. A run of run.py outside a campaign takes the same lock. The campaigns of the other
kinds do not take it. The record is <lab>/.lab/campaigns/<id>.json (format tlaplus-campaign/1).

After each run, a background process (low priority) builds the results tree (study.py analysis build and html).
"""

import shutil
import sys
from pathlib import Path

from probatrix.benchmarks import trees
from probatrix.benchmarks.studylib import lab as labmod
from probatrix.benchmarks.studylib import lint as lintmod
from probatrix.core import campaign as engine
from probatrix.core import config, layout, toolkind
from probatrix.core.campaign import FAILED, PLANNED, RUNNING, SKIPPED, CampaignError
from probatrix.core.design import Design, repo_rel
from probatrix.tlaplus import importer, tools
from probatrix.tlaplus import kind as kindmod

ERRORS = (labmod.LabError, importer.ImportLabError, tools.ToolError)
LOCK_KEY = "host"
RESOURCE = engine.Resource("tlc", lambda key: key)
TOOLS = ("tlc", "traces")        # the tools that run.py runs


def root_path():
    """The design root of the kind tlaplus."""
    for r in config.project().roots:
        if r.kind == kindmod.KIND.name:
            return r.path
    raise CampaignError("the Project has no design root of the kind tlaplus")


def run_py():
    return config.project().repo / "scripts" / "probatrix" / "tlaplus" / "run.py"


# ------------------------------------------------------------ plan
def plan(folder, only=None, skip=None, design=None):
    """The experiments of a campaign: [{experiment, study, design, state, ...}]."""
    design = design or Design(root_path())
    path, one = toolkind.resolve(folder, design)
    one = design.canonical(one) if one else one
    only = [design.canonical(x) for x in only] if only else only
    skip = [design.canonical(x) for x in skip] if skip else skip
    items = [(p, e) for p, e in toolkind.experiments_of(design, path) if one is None or e == one]
    if one is not None and not items:
        raise CampaignError(f"experiment {one} is not an experiment of the study {path}")
    out = []
    for p, e in items:
        if only and e not in only:
            continue
        ex = design.experiment(e)
        item = {"experiment": e, "study": p, "design": repo_rel(ex.folder / "experiment.yaml"), "state": PLANNED}
        if skip and e in skip:
            item.update(state=SKIPPED, note="--skip")
        elif ex.data["tool"] not in TOOLS:
            item.update(state=SKIPPED, note=f"the tool {ex.data['tool']} has no run tool (run.py runs {', '.join(TOOLS)})")
        out.append(item)
    if not any(i["state"] == PLANNED for i in out):
        raise CampaignError("no experiments to run")
    return out


# ------------------------------------------------------------ pre-flight check
def preflight(lab, items, design, hwcheck=True, warn_as_error=False, log=print, locked=False):
    """The pre-flight check: [(status, what, text)] with status ok / warn / fail. locked: the campaign holds the
    TLC lock already, so the free-lock check is left out."""
    out = []

    def add(status, what, text=""):
        out.append((status, what, text))
        log(f"  {status:4} {what}{': ' + text if text else ''}")

    todo = [e for e in items if e["state"] in (PLANNED, FAILED, RUNNING)]
    repo = config.project().repo
    rev, dirty = trees.repo_state(repo)
    add("fail" if dirty else "ok", "design repo", f"{repo} at {rev[:12]}" + (" is dirty" if dirty else ""))
    problems = lintmod.lint(root=root_path())
    mine = list({str(p): p for e in todo
                 for p in lintmod.lint_for_experiment(repo / e["design"], problems)}.values())
    errors = [p for p in mine if p.severity == lintmod.ERROR]
    if errors:
        add("fail", "lint", f"{len(errors)} errors, first: {errors[0]}")
    elif mine:
        add("fail" if warn_as_error else "warn", "lint", f"{len(mine)} warnings (study.py design lint)")
    else:
        add("ok", "lint")
    for status, what, text in tools.check(lab, repo):
        add(status, what, text)
    free = shutil.disk_usage(lab.results if lab.results.exists() else lab.folder).free
    add("ok" if free > 2**30 else "fail", "disk", f"{free / 2**30:.0f} GiB free")
    if not locked:
        holder = engine.lock_holder(lab, RESOURCE, LOCK_KEY)
        add("fail" if holder else "ok", "tlc lock", f"held by the campaign {holder}" if holder else "free")
    return out


class Post(toolkind.Post):
    """The results build after each run: study.py analysis build, then html."""


class TlaplusHooks(engine.Hooks):
    """The hooks of the engine for the kind tlaplus: the lock of the TLC runs (one at a time)."""

    kind = kindmod.KIND
    resource = RESOURCE

    def resource_keys(self, data):
        return [LOCK_KEY]

    def preflight(self, lab, items, design, hwcheck, warn_as_error, log, locked):
        return preflight(lab, items, design, hwcheck=hwcheck, warn_as_error=warn_as_error, log=log, locked=locked)

    def run_of_campaign(self, lab, e, cid):
        return toolkind.run_of_campaign(lab, e, cid)

    def ensure_instance(self, lab, design, e, log):
        return importer.ensure_instances(design, lab.results / design.top.name, e["study"])

    def run_command(self, rec, e, folder, warn_as_error):
        d = rec.data
        cmd = [sys.executable, run_py(), config.project().repo / e["design"], "--out", folder,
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
    items = plan(args.folder, args.only, args.skip, design)
    res = preflight(lab, items, design, warn_as_error=args.warn_as_error)
    bad = [r for r in res if r[0] == "fail"]
    print(f"{len(bad)} checks failed" if bad else "the pre-flight check passed")
    return 1 if bad else 0


def cmd_run(args):
    lab = labmod.require()
    design = Design(root_path())
    items = plan(args.folder, args.only, args.skip, design)
    rec = engine.new_record(lab, args.folder, None, items, ["study.py", *sys.argv[1:]], TlaplusHooks(),
                            role=args.role, reason=args.reason)
    print(f"campaign {rec.id}: {sum(e['state'] == PLANNED for e in items)} experiments, record {rec.path}")
    return 1 if engine.run_campaign(rec, TlaplusHooks(), design=design, warn_as_error=args.warn_as_error) else 0


def cmd_resume(args):
    lab = labmod.require()
    rec = engine.Record(lab, args.id)
    if rec.data is None:
        raise CampaignError(f"no campaign {args.id} in {lab.campaigns}")
    return 1 if engine.run_campaign(rec, TlaplusHooks(), design=Design(root_path()),
                                    warn_as_error=args.warn_as_error) else 0


def add_tlaplus(sub):
    """Add the command tlaplus to the subparsers sub."""
    tla = sub.add_parser("tlaplus", help="TLC runs (model checks, trace check): campaigns in a lab space").add_subparsers(
        dest="tlaplus_cmd", required=True)
    camp = tla.add_parser("campaign", help="run the experiments below a folder").add_subparsers(
        dest="campaign_cmd", required=True)
    for name, text in (("check", "the pre-flight check"),
                       ("run", "check, then run each experiment and add each run to its instance")):
        s = camp.add_parser(name, help=text)
        s.add_argument("folder", metavar="FOLDER", help="a study or experiment folder of validation/formal/kernel-spec")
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
    s = camp.add_parser("resume", help="run the experiments of a campaign that are not done")
    s.add_argument("id", metavar="ID")
    s.add_argument("--warn-as-error", action="store_true")
    s.set_defaults(func=cmd_resume)


COMMANDS = {"tlaplus": add_tlaplus}
