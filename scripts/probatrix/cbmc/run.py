#!/usr/bin/env python3
# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""Run a CBMC experiment from a pinned, clean repo and a pinned, clean Zephyr tree, and record its provenance.

    run.py validation/formal/kernel-cbmc/st-sem/ex-sem-step/experiment.yaml --out <dir> --tree <tree> [--only ID ...]

Rules (a run stops before it runs CBMC if one is broken):

- The safety repo that holds this script and the experiment file is clean, and it stays at the same commit
  during the run (checked before each point).
- The Zephyr tree (validation/trees/<tree>.yml; `study.py trees setup` makes it) is at its pin and clean. The
  experiment names the trees it can run on (key trees); --tree chooses one (default: the first).
- The CBMC runs are a part of the Zephyr build of the unit test application tests/kernel/unit/sem (the scenarios
  kernel.unit.sem.cbmc.<poll>.<model>, CONFIG_KERNEL_UNIT_CBMC). One twister run in build-only mode, in the
  west workspace of the tree, with ZEPHYR_MODULES = this safety repo and into a build folder outside the tree,
  makes the results of all points (mode step and reach). The tree stays clean. The twister command is in
  twister/command.txt of the run folder, its output in twister/run.log.
- The tools are recorded, not checked: cbmc --version, goto-cc --version, the host architecture, the SDK.

Each point of the mode step and reach is one CBMC run of the build (cbmc.json and cbmc.txt of the build folder
are copied to the point). The mode mutants runs mutants.py of the folder tests/kernel/unit/sem/cbmc, which runs
its own twister build (one build for all mutants). The run is for one tree.
The ILP32 scenarios need an x86 host (gcc -m32). On another host, choose the LP64 points with --only.

Output: <out>/<experiment>/<UTC time>/ (in an instance folder: <out>/ex-<experiment>/<UTC time>/) with the fixed
raw file set of adapter.py. At the end, run.py writes the seal <UTC time>.sha256 beside the run folder (core/seal.py)
and <UTC time>.run.json. If <out> is the folder of a study instance (it has instance.json), run.py adds the run to
its run list (--role, --reason; --campaign names the campaign in the entry). A run that stops before its seal leaves
<UTC time>.failed.json beside its folder. Such a run is not in a run list.

--local-zephyr PATH uses a Zephyr checkout that is not the pinned tree (for development, for example the Zephyr of the
workspace). Such a run is not evidence: its role is excluded.
--only runs some points; the role must be given then (evidence only if you mean it).
"""

import argparse
import datetime
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from probatrix.benchmarks import trees as trees_mod  # noqa: E402
from probatrix.benchmarks.studylib import lab as labmod  # noqa: E402
from probatrix.cbmc import adapter  # noqa: E402
from probatrix.cbmc import kind as cbmckind  # noqa: E402
from probatrix.cbmc import review  # noqa: E402
from probatrix.core import config, jsonout, runner, schema, toolkind  # noqa: E402
from probatrix.core.errors import RunError  # noqa: E402
from probatrix.core import subject  # noqa: E402

KIND = cbmckind.KIND
CBMC_DIR = Path("tests") / "kernel" / "unit" / "sem" / "cbmc"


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


def zephyr_info(zephyr):
    """The commit of the tree and the blob id of kernel/sem.c in it."""
    rev = runner.git("rev-parse", "HEAD", cwd=zephyr)
    return {"commit": rev, "sem_c_blob": runner.git("rev-parse", "HEAD:kernel/sem.c", cwd=zephyr)}


def tool_env(zephyr, workspace, sdk, build):
    """The environment of twister and mutants.py: no ZEPHYR_* variable of the caller; the tree, its workspace,
    the SDK and the build folder. The Python of this run is first in PATH, so twister uses its packages."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("ZEPHYR_")}
    env.update(ZEPHYR_BASE=str(zephyr), ZEPHYR_TOOLCHAIN_VARIANT="zephyr", ZEPHYR_SDK_INSTALL_DIR=str(sdk),
               CBMC_WS=str(workspace), CBMC_BUILD=str(build),
               PATH=f"{Path(sys.executable).parent}{os.pathsep}{os.environ.get('PATH', '')}")
    return env


def run_logged(cmd, env, log, cwd=None):
    """Run cmd, write its output to log, return (exit status, seconds)."""
    t0 = time.monotonic()
    with open(log, "w") as f:
        rc = subprocess.run([str(c) for c in cmd], env=env, cwd=cwd, stdout=f, stderr=subprocess.STDOUT).returncode
    return rc, time.monotonic() - t0


def check_repo_unchanged(repo, rev):
    stop_on_run_error(runner.check_unchanged, repo, rev)


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


# ------------------------------------------------------------ the points
def scenario_of(axes):
    return f"kernel.unit.sem.cbmc.{axes['poll']}.{axes['model']}"


def twister_command(points, zephyr, repo, outdir):
    """The argument list of the twister run (build only) for the scenarios of the points."""
    cmd = [sys.executable, str(Path(zephyr) / "scripts" / "twister"), "-T", str(Path(repo) / "tests/kernel/unit/sem"),
           "-p", "unit_testing", f"-x=ZEPHYR_MODULES={repo}"]
    for s in sorted({scenario_of(p["axes"]) for p in points}):
        cmd += ["-s", s]
    return cmd + ["--build-only", "-j", "1", "-O", str(outdir)]


def command_text(cmd, cwd, env):
    """The text of twister/command.txt: the folder, the variables that the run sets, and the command."""
    sets = [f"{k}={shlex.quote(env[k])}" for k in ("ZEPHYR_BASE", "ZEPHYR_TOOLCHAIN_VARIANT", "ZEPHYR_SDK_INSTALL_DIR")]
    return (f"cd {shlex.quote(str(cwd))} && env -u ZEPHYR_BASE {' '.join(sets)} {shlex.join(cmd)}\n"
            "# the other ZEPHYR_* variables of the caller are removed\n")


def point_dir(out, axes, name):
    """The folder of one CBMC run in the twister output: <build of the scenario>/cbmc/original/<name>, or None."""
    hits = list(Path(out).glob(f"**/{scenario_of(axes)}/cbmc/original/{name}"))
    return hits[0] if len(hits) == 1 else None


def run_steps(points, mode, run_dir, env, repo, rev, state, zephyr, workspace):
    """Step and reach: one twister build for all points, then the result files of each point."""
    build = Path(env["CBMC_BUILD"])
    check_repo_unchanged(repo, rev)
    tdir = run_dir / "twister"
    tdir.mkdir(parents=True)
    out = build / "twister"
    cmd = twister_command(points, zephyr, repo, out)
    (tdir / "command.txt").write_text(command_text(cmd, workspace, env))
    state.update(step="twister (build with the CBMC runs)", log=tdir / "run.log")
    rc, secs = run_logged(cmd, env, tdir / "run.log", cwd=workspace)
    print(f"  twister: exit {rc}, {secs:.0f} s", flush=True)
    if rc != 0:
        # CBMC exit status 10 (a property fails) is a result and does not fail the build: a failed build is an error
        fail(f"the twister build failed (exit {rc}): {(tdir / 'run.log').read_text().strip()[-600:]}")
    for p in points:
        pid, ax = p["id"], p["axes"]
        pdir = run_dir / "points" / pid
        pdir.mkdir(parents=True)
        name = f"{ax['fn']}-{ax['rtc']}" + ("-reach" if mode == "reach" else "")
        src = point_dir(out, ax, name)
        res = {"point": pid, "expected_failed": p["failed"], "expected_probes": p.get("probes", [])}
        if src is not None and (src / "cbmc.rc").is_file():
            for f in ("cbmc.txt", "cbmc.json"):
                shutil.copyfile(src / f, pdir / f)
            res["cbmc_exit"] = int((src / "cbmc.rc").read_text())
            m = re.search(r"Runtime decision procedure: ([0-9.]+)s", (src / "cbmc.txt").read_text(errors="replace"))
            if m:
                res["seconds"] = float(m.group(1))
        else:
            res["exit"] = 1
        write_json(pdir / "result.json", res)
        print(f"  {pid}: cbmc exit {res.get('cbmc_exit', 'none')}", flush=True)


def run_mutants(points, run_dir, env, repo, rev, state):
    """Mutants: one mutants.py for all points (it makes the baseline of the original sem.c once)."""
    check_repo_unchanged(repo, rev)
    out = Path(env["CBMC_BUILD"]) / "mutants"
    state.update(step="mutants", log=run_dir / "points" / "mutants.log")
    (run_dir / "points").mkdir(parents=True)
    rc, secs = run_logged([repo / CBMC_DIR / "mutants.py", "--out", out, *(p["id"] for p in points)], env,
                          run_dir / "points" / "mutants.log")
    log = (run_dir / "points" / "mutants.log").read_text()
    (run_dir / "points" / "mutants.log").unlink()
    (run_dir / "twister").mkdir(parents=True)
    for src, dst in (("twister-command.txt", "command.txt"), ("twister.log", "run.log")):
        if (out / src).is_file():
            shutil.copyfile(out / src, run_dir / "twister" / dst)
    for p in points:
        pid = p["id"]
        pdir = run_dir / "points" / pid
        pdir.mkdir(parents=True)
        res = out / pid / "result.json"
        data = json.loads(res.read_text()) if res.is_file() else {"verdict": "error", "reason": "no result"}
        write_json(pdir / "result.json", {**data, "point": pid, "exit": rc if not res.is_file() else 0,
                                          "expected": p["expected"]})
        src = next(iter((out / "src").glob(f"*/{pid}.c")), None)
        if data.get("verdict") != "not-applicable" and src is not None and src.is_file():
            shutil.copyfile(src, pdir / "sem.c")
        (pdir / "run.log").write_text("".join(ln + "\n" for ln in log.splitlines() if ln.startswith(f"{pid}:")))
        print(f"  {pid}: {data.get('verdict')}", flush=True)
    print(f"  mutants.py: exit {rc}, {secs:.1f} s", flush=True)
    if rc not in (0, 1):
        fail(f"mutants.py stopped with exit status {rc}: {log.strip()[-300:]}")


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
    p.add_argument("--dry-run", action="store_true", help="check and list the points, do not run CBMC")
    p.add_argument("--keep-build", action="store_true", help="keep the build folder (autoconf.h, cbmc output)")
    p.add_argument("--role", choices=adapter.ROLES, help="the role of the run in the run list (default: by the "
                   "rules of adapter.assign_role; with --only it must be given)")
    p.add_argument("--reason", help="the reason of a role other than evidence")
    p.add_argument("--campaign", help="the id of the campaign that starts the run (in the run-list entry)")
    p.add_argument("--warn-as-error", action="store_true", help="stop if the design lint finds a problem")
    args = p.parse_args(argv)

    exp_path = Path(args.experiment).resolve()
    exp_text = exp_path.read_text()
    exp = yaml.safe_load(exp_text)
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
    for t in ("cbmc", "goto-cc", "goto-instrument"):
        if shutil.which(t) is None:
            fail(f"{t} is not installed")
    mode = exp["mode"]
    if mode != "mutants" and platform.machine() not in ("x86_64", "AMD64") and not args.dry_run:
        ilp32 = [pt["id"] for pt in points if pt["axes"].get("model") == "ilp32"]
        if ilp32:
            fail(f"{len(ilp32)} points need an ILP32 build (gcc -m32, an x86 host); this host is "
                 f"{platform.machine()}. Choose the other points with --only.")
    print(f"safety {rev[:12]}  tree {tree} (zephyr {zrev[:12]}{', local' if args.local_zephyr else ''})  "
          f"{mode}  {len(points)} points", flush=True)
    if args.dry_run:
        for pt in points:
            print(f"  {pt['id']}")
        return 0

    # 2. Output folder and pinned ref.
    started = datetime.datetime.now(datetime.timezone.utc)
    run_dir = runner.run_folder(out, exp["name"], started)
    runner.pin_run(KIND, repo, rev, exp["name"], run_dir.name)
    build = Path(tempfile.mkdtemp(prefix="cbmc-build-", dir=lab.folder / ".lab" if lab and (lab.folder / ".lab").is_dir() else None))
    env = tool_env(zephyr, workspace, sdk, build)
    state = {"step": "start", "log": None}

    def body():
        # 3. Records of the subject and the tools, the build of autoconf.h, the points.
        rec = subject.record(rev, exp, repo)
        rec.pop("jar_pin", None)       # a tlaplus field
        rec["review"] = review.facts(rec["revision"], repo)       # D38: the adapter never runs git
        rec["zephyr"] = zephyr_info(zephyr)
        write_json(run_dir / "subject.json", rec)
        write_json(run_dir / "tools.json", {
            "cbmc": tool_version(["cbmc", "--version"]), "goto-cc": tool_version(["goto-cc", "--version"]),
            "host": {"arch": platform.machine(), "node": platform.node(), "system": platform.platform()},
            "sdk": {"path": str(sdk), "version": (Path(sdk) / "sdk_version").read_text().strip()},
            "python": sys.version.split()[0]})
        job = {"format": KIND.format_id("job", 1), "experiment": exp["name"], "mode": mode, "tree": tree_state,
               "repo": {"rev": rev, "dirty": False}, "started": started.isoformat(), "finished": None,
               "status": "incomplete", "only": bool(args.only), "points": [{"id": pt["id"], "axes": pt["axes"]}
                                                                          for pt in points]}
        write_json(run_dir / "job.json", job)
        if mode == "mutants":
            run_mutants(points, run_dir, env, repo, rev, state)
        else:
            run_steps(points, mode, run_dir, env, repo, rev, state, zephyr, workspace)
        # the tree must be as clean after the run as before it
        state["step"] = "check the tree"
        zrev2, zdirty2 = trees_mod.repo_state(zephyr)
        if zrev2 != zrev or bool(zdirty2) != bool(zdirty):
            fail(f"the tree {zephyr} changed during the run (was {zrev[:12]}, now {zrev2[:12]}"
                 f"{', dirty' if zdirty2 else ''})")
        check_repo_unchanged(repo, rev)
        job["finished"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        job["status"] = "complete"
        write_json(run_dir / "job.json", job)

    try:
        runner.guarded(KIND, run_dir, exp["name"], state, body)
    finally:
        if args.keep_build:
            print(f"build folder {build}", flush=True)
        else:
            shutil.rmtree(build, ignore_errors=True)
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
