#!/usr/bin/env python3
# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""Run a twister experiment from a pinned, clean repo and a pinned, clean Zephyr tree, and record its provenance.

    run.py validation/testing/kernel-tests/st-sem/ex-sem-unit/experiment.yaml --out <dir> --tree <tree> [--only ID ...]

Rules (a run stops before it runs twister if one is broken):

- The safety repo that holds this script and the experiment file is clean, and it stays at the same commit
  during the run (checked before each twister run).
- The Zephyr tree (validation/trees/<tree>.yml; `study.py trees setup` makes it) is at its pin and clean. The
  experiment names the trees it can run on (key trees); --tree chooses one (default: the first).
- The tools are recorded, not checked: the host, the SDK, the compiler, python. The Zephyr version is in the
  twister.json of each group.

A run has one twister run for each root of the list (lists.py): the root safety (the unit tests, with
-x=ZEPHYR_MODULES=<this safety repo>) and the root zephyr (the tests of the tree). Twister starts in the west
workspace of the tree, with a clean environment (no ZEPHYR_* variable of the caller) and ZEPHYR_BASE =
<tree>/zephyr. It gets -T for each test folder, -s for each scenario and -p for each platform of the group,
and its own output folder in the run folder. The exit status of twister is recorded, not judged: a failed test
is a result. The twister run can also select scenario and platform pairs that the list does not have (twister
builds the product of -s and -p); the adapter ignores them.

Output: <out>/<experiment>/<UTC time>/ (in an instance folder: <out>/ex-<experiment>/<UTC time>/) with the fixed
raw file set of adapter.py. After a twister run, run.py deletes the build products (binaries, objects) and keeps
the files of adapter.KEEP. At the end, run.py writes the seal <UTC time>.sha256 beside the run folder
(core/seal.py) and <UTC time>.run.json. If <out> is the folder of a study instance (it has instance.json), run.py
adds the run to its run list (--role, --reason; --campaign names the campaign in the entry). A run that stops
before its seal leaves <UTC time>.failed.json beside its folder. Such a run is not in a run list.

--local-zephyr PATH uses a Zephyr checkout that is not the pinned tree (for development). Such a run is not
evidence: its role is excluded.
--only runs some points; the role must be given then (evidence only if you mean it).
"""

import argparse
import datetime
import json
import os
import platform
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from probatrix.benchmarks import trees as trees_mod  # noqa: E402
from probatrix.benchmarks.studylib import lab as labmod  # noqa: E402
from probatrix.core import config, jsonout, runner, schema, seal, toolkind  # noqa: E402
from probatrix.core.errors import RunError  # noqa: E402
from probatrix.tlaplus import subject  # noqa: E402
from probatrix.twister import adapter, lists  # noqa: E402
from probatrix.twister import kind as twisterkind  # noqa: E402

KIND = twisterkind.KIND
HOST_TOOLS = ("cmake", "ninja", "gcc")


def fail(msg):
    sys.exit(f"error: {msg}")


def stop_on_run_error(call, *args, **kw):
    """call(...); a RunError of core/runner.py becomes the stop of this tool (fail)."""
    try:
        return call(*args, **kw)
    except RunError as e:
        fail(str(e))


def tool_version(cmd, env=None):
    """The first line of the version text of a tool, or None if it is not installed."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, env=env)
    except FileNotFoundError:
        return None
    return ((r.stdout or r.stderr).strip().splitlines() or [None])[0]


def tool_env(zephyr, sdk):
    """The environment of twister: no ZEPHYR_* variable of the caller; the tree, the toolchain variant and the SDK.
    The Python of this run is first in PATH, so twister uses its packages."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("ZEPHYR_")}
    env.update(ZEPHYR_BASE=str(zephyr), ZEPHYR_TOOLCHAIN_VARIANT="zephyr", ZEPHYR_SDK_INSTALL_DIR=str(sdk),
               PATH=f"{Path(sys.executable).parent}{os.pathsep}{os.environ.get('PATH', '')}")
    return env


def twister_command(root, tests, zephyr, repo, outdir):
    """The argument list of one twister run for the Tests of one root (see lists.groups)."""
    base = Path(repo) if root == "safety" else Path(zephyr)
    cmd = [sys.executable, str(Path(zephyr) / "scripts" / "twister")]
    for p in dict.fromkeys(t.path for t in tests):
        cmd += ["-T", str(base / p)]
    for s in dict.fromkeys(t.scenario for t in tests):
        cmd += ["-s", s]
    for p in dict.fromkeys(t.platform for t in tests):
        cmd += ["-p", p]
    cmd += ["-O", str(outdir)]
    if root == "safety":
        cmd += [f"-x=ZEPHYR_MODULES={repo}"]
    return cmd


def command_text(cmd, cwd, env):
    """The text of command.txt: the folder, the variables that the run sets, and the command."""
    sets = [f"{k}={shlex.quote(env[k])}" for k in ("ZEPHYR_BASE", "ZEPHYR_TOOLCHAIN_VARIANT", "ZEPHYR_SDK_INSTALL_DIR")]
    return (f"cd {shlex.quote(str(cwd))} && env -u ZEPHYR_BASE {' '.join(sets)} {shlex.join(cmd)}\n"
            "# the other ZEPHYR_* variables of the caller are removed\n")


def prune(outdir):
    """Delete the build products below outdir: keep the files of adapter.KEEP, remove the empty folders."""
    for dirpath, _dirs, files in os.walk(outdir):
        for f in files:
            if f not in adapter.KEEP:
                os.remove(os.path.join(dirpath, f))
    for dirpath, _dirs, _files in os.walk(outdir, topdown=False):
        if dirpath != str(outdir) and not os.listdir(dirpath):
            os.rmdir(dirpath)


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


def run_group(root, tests, run_dir, zephyr, workspace, env, repo, rev, state):
    """One twister run for the tests of one root. Return the group record of job.json."""
    runner.check_unchanged(repo, rev)
    gdir = run_dir / "twister" / root
    out = gdir / "out"
    gdir.mkdir(parents=True)
    cmd = twister_command(root, tests, zephyr, repo, out)
    (gdir / "command.txt").write_text(command_text(cmd, workspace, env))
    state.update(step=f"twister {root}", log=gdir / "run.log")
    print(f"  twister {root}: {len(tests)} points", flush=True)
    t0 = time.monotonic()
    with open(gdir / "run.log", "w") as f:
        rc = subprocess.run(cmd, cwd=workspace, env=env, stdout=f, stderr=subprocess.STDOUT).returncode
    secs = time.monotonic() - t0
    if out.is_dir():
        prune(out)
    print(f"  twister {root}: exit {rc}, {secs:.0f} s", flush=True)
    if not (out / "twister.json").is_file():
        print(f"  warning: twister {root} wrote no twister.json (see {gdir / 'run.log'})", flush=True)
    return {"root": root, "dir": f"twister/{root}", "points": [t.id for t in tests], "exit": rc,
            "seconds": round(secs, 1)}


# ------------------------------------------------------------ main
def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("experiment")
    p.add_argument("--out", required=True)
    p.add_argument("--tree", help="the tree of the run (default: the first tree of the experiment)")
    p.add_argument("--trees-root")
    p.add_argument("--local-zephyr", metavar="PATH", help="a Zephyr checkout that is not the pinned tree "
                   "(development; the run is not evidence)")
    p.add_argument("--only", nargs="*", help="run only these point ids")
    p.add_argument("--dry-run", action="store_true", help="check and list the points and the commands, do not run twister")
    p.add_argument("--role", choices=adapter.ROLES, help="the role of the run in the run list (default: by the "
                   "rules of adapter.assign_role; with --only it must be given)")
    p.add_argument("--reason", help="the reason of a role other than evidence")
    p.add_argument("--campaign", help="the id of the campaign that starts the run (in the run-list entry)")
    p.add_argument("--warn-as-error", action="store_true", help="stop if the design lint finds a problem")
    args = p.parse_args(argv)

    exp_path = Path(args.experiment).resolve()
    exp = yaml.safe_load(exp_path.read_text())
    try:
        schema.check("experiment", exp, exp_path, KIND.schema_prefix)
    except schema.SchemaError as e:
        fail(str(e))

    # 1. Provenance checks, before anything runs.
    repo = config.project().repo
    rev, dirty = runner.repo_state(repo)
    stop_on_run_error(runner.check_clean, repo, dirty)
    stop_on_run_error(runner.check_inside, exp_path, repo)
    lab = labmod.find()
    if lab and lab.repo.resolve() != repo.resolve():
        fail(f"this is run.py of {repo}; the lab space {lab.folder} uses the design repo {lab.repo}")
    from probatrix.benchmarks.studylib import lint
    root = config.project().root_of(exp_path)
    problems = lint.lint_for_experiment(exp_path, lint.lint(root=root.path if root else None))
    for pr in problems:
        print(f"lint {pr}", flush=True)
    if problems and args.warn_as_error:
        fail(f"{len(problems)} lint problems (--warn-as-error)")

    tree = args.tree or exp["trees"][0]
    if tree not in exp["trees"]:
        fail(f"the experiment {exp['name']} runs on the trees {', '.join(exp['trees'])}, not on {tree}")
    cfg = trees_mod.load(args.trees_root)
    try:
        sdk = trees_mod.check_toolchain(cfg)
        if tree not in cfg["trees"]:
            raise trees_mod.TreeError(f"unknown tree '{tree}'")
        pin = cfg["trees"][tree]["repos"]["zephyr"]["rev"]
        if args.local_zephyr:
            zephyr = Path(args.local_zephyr).resolve()
            workspace = zephyr.parent
            zrev, zdirty = trees_mod.repo_state(zephyr)
        else:
            trees_mod.check_tree(cfg, tree, ["zephyr"])
            zephyr = trees_mod.repo_dir(cfg, tree, "zephyr")
            workspace = cfg["root"] / tree
            zrev, zdirty = trees_mod.repo_state(zephyr)
    except trees_mod.TreeError as e:
        fail(str(e))
    tree_state = {"name": tree, "rev": zrev, "pin": pin, "dirty": bool(zdirty), "local": bool(args.local_zephyr),
                  "path": str(zephyr)}

    points = KIND.points(exp)
    design_ids = [pt["id"] for pt in points]
    if args.only:
        unknown = [i for i in args.only if i not in design_ids]
        if unknown:
            fail(f"no such points: {', '.join(unknown)}")
        points = [pt for pt in points if pt["id"] in args.only]
    if not points:
        fail("no points to run")
    out = Path(args.out).resolve()
    if runner.in_instance(out) and args.only and args.role is None:
        fail("a run of some points (--only) into an instance needs --role")
    for t in HOST_TOOLS:
        if shutil.which(t) is None:
            fail(f"{t} is not installed")

    tests = [t for t in KIND.lines(exp) if t.id in {pt["id"] for pt in points}]
    groups = lists.groups(tests)
    env = tool_env(zephyr, sdk)
    print(f"safety {rev[:12]}  tree {tree} (zephyr {zrev[:12]}{', local' if args.local_zephyr else ''})  "
          f"{len(points)} points, {len(groups)} twister runs", flush=True)
    if args.dry_run:
        for root_, ts in groups.items():
            print(command_text(twister_command(root_, ts, zephyr, repo, "<out>"), workspace, env), end="")
            for t in ts:
                print(f"  {t.id}")
        return 0

    # 2. Output folder and pinned ref.
    started = datetime.datetime.now(datetime.timezone.utc)
    run_dir = runner.run_folder(out, exp["name"], started)
    runner.pin_run(KIND, repo, rev, exp["name"], run_dir.name)
    state = {"step": "start", "log": None}

    def body():
        # 3. Records of the subject and the tools, the twister runs.
        rec = subject.record(rev, exp, repo)
        rec.pop("jar_pin", None)       # a tlaplus field
        rec["zephyr"] = {"commit": zrev}
        write_json(run_dir / "subject.json", rec)
        write_json(run_dir / "tools.json", {
            "host": {"arch": platform.machine(), "node": platform.node(), "system": platform.platform()},
            "sdk": {"path": str(sdk), "version": (Path(sdk) / "sdk_version").read_text().strip()},
            "gcc": tool_version(["gcc", "--version"]), "cmake": tool_version(["cmake", "--version"]),
            "python": sys.version.split()[0]})
        job = {"format": KIND.format_id("job", 1), "experiment": exp["name"], "tree": tree_state,
               "repo": {"rev": rev, "dirty": False}, "started": started.isoformat(), "finished": None,
               "status": "incomplete", "only": bool(args.only), "groups": [],
               "points": [{"id": pt["id"], "axes": pt["axes"], "allow": pt["allow"]} for pt in points]}
        write_json(run_dir / "job.json", job)
        for root_, ts in groups.items():
            job["groups"].append(run_group(root_, ts, run_dir, zephyr, workspace, env, repo, rev, state))
            write_json(run_dir / "job.json", job)
        # the tree must be as clean after the run as before it
        state["step"] = "check the tree"
        zrev2, zdirty2 = trees_mod.repo_state(zephyr)
        if zrev2 != zrev or bool(zdirty2) != bool(zdirty):
            fail(f"the tree {zephyr} changed during the run (was {zrev[:12]}, now {zrev2[:12]}"
                 f"{', dirty' if zdirty2 else ''})")
        stop_on_run_error(runner.check_unchanged, repo, rev)
        job["finished"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        job["status"] = "complete"
        write_json(run_dir / "job.json", job)

    runner.guarded(KIND, run_dir, exp["name"], state, body)
    digest = runner.finish(run_dir)

    # 4. The role, the run.json, the run list.
    raw = adapter.Raw(run_dir)
    ev, reasons = adapter.evidence_of(raw)
    current = subject.record(rev, exp, repo)
    lines = {"missing": [i for i in design_ids if i not in {pt["id"] for pt in points}]}
    role, reason = adapter.assign_role(json.loads((run_dir / "subject.json").read_text()), current, reasons, lines)
    if args.role:
        role, reason = args.role, args.reason or reason
    if role != "evidence" and not reason:
        fail(f"the role {role} needs a reason (--reason)")
    print(f"role {role}" + (f": {reason}" if reason else ""), flush=True)
    run_id = f"{exp['name']}/{run_dir.name}"
    made_by = {"tool": KIND.tool, "safety_rev": rev}
    jsonout.write(run_dir.parent / f"{run_dir.name}.run.json", adapter.run_json(run_dir, run_id, digest, made_by, exp_path))
    if runner.in_instance(out):
        stop_on_run_error(runner.add_to_run_list, out, run_dir, add_run, ValueError,
                          role=role, reason=reason, campaign=args.campaign, tree=tree)
    return 0


def add_run(folder, run_dir, role="evidence", reason=None, campaign=None, tree=None):
    """Add the run to the run list of the instance folder; return the run id."""
    return toolkind.add_run(folder, run_dir, role=role, reason=reason, campaign=campaign, tree=tree)


if __name__ == "__main__":
    sys.exit(main())
