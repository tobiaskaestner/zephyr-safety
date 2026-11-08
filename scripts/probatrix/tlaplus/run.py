#!/usr/bin/env python3
# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""Run a TLC experiment (model checks or the trace check) from a pinned, clean repo in a lab space.

    run.py validation/formal/kernel-spec/st-design-properties/ex-mc-expected/experiment.yaml --out <dir> [--only ID ...]

This is the run tool of the kind tlaplus. It replaced the ssh runner scripts/tla/run_tlc_remote.py (removed; the
importer still reads its old runs). It runs on the host that has TLC, in a lab space, and makes the same raw run
folder that the old runner left, so tlc.py (the adapter) and the evidence rule are the same.

Rules (a run stops before it runs TLC if one is broken):

- The safety repo that holds this script and the experiment file is clean, and it stays at the same commit
  during the run (checked before each step). The run is a pinned run: the code is a commit.
- The jar is the jar of the pin of the commit (scripts/tla/tla2tools.sha256), from the archive of the lab space
  ([tlaplus] archive of .lab/config: <archive>/tla2tools/sha256-<hash>/tla2tools.jar), and its hash is checked.
  The JDK is [tlaplus] java_home. A missing key is an error.
- TLC runs with one worker in each process (evidence needs it). The selftest runs first, with one worker. If it
  fails, no model runs and the run fails. Jobs, heap and memory budget come from the key resources of the experiment,
  else the defaults of the old runner (6 jobs, 2g heap, 20g budget; at most 8 jobs). The processes run with
  nice -n 10. The state folders of TLC are deleted after the run.
- Outside a campaign, the run takes the lock of the TLC campaigns of the lab space (one TLC run at a time:
  memory). A campaign holds that lock itself and starts this tool with --campaign.

Tools: the experiment tool tlc runs scripts/tla/run_tlc.sh (the mc.yaml files below spec/tla/verification/mc, the
runs that the keys tags and exclude_tags of the experiment select: TLC_TAGS, TLC_EXCLUDE_TAGS);
the tool traces runs scripts/tla/check_traces.py check (the list file spec/tla/verification/trace/expected.txt).
tlc-simulate and apalache have no run tool.

Output: <out>/<experiment>/<UTC time>/ (in an instance folder: <out>/ex-<experiment>/<UTC time>/): job.json,
meta.env, results.txt, out/ (results.tsv and the log of each line), selftest/, rss.txt (peak memory of each TLC
process), subject.json. At the end, run.py writes the seal <UTC time>.sha256 beside the run folder (core/seal.py) and
<UTC time>.run.json. If <out> is the folder of a study instance (it has instance.json), run.py adds the run to
its run list. The role is "evidence" if the evidence rule (tlc.evidence_reasons), the subject trees and the lines
agree (the rule of the import: importer.assign_role); else "historical" with the reasons. --role and --reason
set it. A run that stops before its seal leaves <UTC time>.failed.json beside its folder.

--only runs some lines (module:config; for the trace check config:test). Such a run lacks lines, so it is
historical. --archive and --java-home replace the keys of the lab space (for a host without one).
--dry-run checks everything and lists the lines.
"""

import argparse
import datetime
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

from probatrix.benchmarks.studylib import lab as labmod  # noqa: E402
from probatrix.core import campaign as engine  # noqa: E402
from probatrix.core import config, jsonout, runner, schema, toolkind  # noqa: E402
from probatrix.core.errors import CampaignError, RunError  # noqa: E402
from probatrix.tlaplus import campaign as tlacampaign  # noqa: E402
from probatrix.tlaplus import importer, lists, subject, tlc, tools  # noqa: E402
from probatrix.tlaplus import kind as tlakind  # noqa: E402

KIND = tlakind.KIND
DEFAULT_JOBS = 6            # the lab host has 6 cores, 12 hardware threads
MAX_JOBS = 8                # lab rule: at most 8 of the 12 hardware threads
DEFAULT_HEAP = "2g"         # heap of a line without heap=
DEFAULT_BUDGET = "20g"      # sum of the heaps of the lines that run together
GC_THREADS = 2              # ParallelGC threads of each TLC process
SELFTEST_HEAP = "512m"
NICE = 10
RSS_SECONDS = 5
SIZE = re.compile(r"^[0-9]+[gGmM]$")
TOOLS_DIR = Path("scripts") / "tla"
LOCK_KEY = tlacampaign.LOCK_KEY


def fail(msg):
    sys.exit(f"error: {msg}")


def stop_on_run_error(call, *args, **kw):
    """call(...); a RunError of core/runner.py becomes the stop of this tool (fail)."""
    try:
        return call(*args, **kw)
    except RunError as e:
        fail(str(e))


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


def meminfo(key):
    """A value (kB) of /proc/meminfo, or None."""
    try:
        for ln in Path("/proc/meminfo").read_text().splitlines():
            if ln.startswith(key + ":"):
                return int(ln.split()[1])
    except (OSError, ValueError):
        pass
    return None


def limits(exp):
    """(jobs, heap, mem_budget) of the experiment: its key resources over the defaults. A text if wrong."""
    r = exp.get("resources") or {}
    jobs, heap, budget = r.get("jobs", DEFAULT_JOBS), r.get("heap", DEFAULT_HEAP), r.get("mem_budget", DEFAULT_BUDGET)
    if not 1 <= jobs <= MAX_JOBS:
        fail(f"jobs {jobs}: the lab rule is at most {MAX_JOBS} jobs")
    for name, v in (("heap", heap), ("mem_budget", budget)):
        if not SIZE.match(str(v)):
            fail(f"resources {name} {v!r} is not a size like 2g or 512m")
    return jobs, str(heap), str(budget)


def suite_of(exp):
    """(suite, list name) of a tlc experiment: the suite mc of run_tlc.sh (the mc.yaml files below
    spec/tla/verification/mc) and the name of its selection (lists.list_name)."""
    if exp["list"] != tlakind.MC_LIST:
        fail(f"the list {exp['list']} is not the folder of the mc.yaml files ({tlakind.MC_LIST})")
    return "mc", lists.list_name(exp)


# ------------------------------------------------------------ the peak memory
def sample_rss(run_dir, out, stop, interval=RSS_SECONDS, proc="/proc"):
    """Every interval seconds, until stop is set: one line "<time> <state folder name> <VmHWM kB>" for each TLC
    process of this run (the argument of -metadir is a folder below run_dir) into the file out."""
    prefix = f"{run_dir}/".encode()
    while not stop.is_set():
        lines = []
        for pid in (p for p in os.listdir(proc) if p.isdigit()):
            try:
                args = (Path(proc) / pid / "cmdline").read_bytes().split(b"\0")
                i = args.index(b"-metadir")
                meta = args[i + 1]
                if not meta.startswith(prefix):
                    continue
                for ln in (Path(proc) / pid / "status").read_text().splitlines():
                    if ln.startswith("VmHWM:"):
                        lines.append(f"{int(time.time())} {meta.rsplit(b'/', 1)[-1].decode()} {ln.split()[1]}\n")
            except (OSError, ValueError, IndexError):
                continue
        if lines:
            with open(out, "a") as f:
                f.writelines(lines)
        stop.wait(interval)


# ------------------------------------------------------------ the steps
def run_step(cmd, env, results, label):
    """Run cmd (under nice) with its output appended to results.txt; return the exit status."""
    with open(results, "a") as f:
        f.write(f"== {label}\n")
        f.flush()
        return subprocess.run(["nice", "-n", str(NICE), *map(str, cmd)], env=env, stdout=f,
                              stderr=subprocess.STDOUT).returncode


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("experiment")
    p.add_argument("--out", required=True)
    p.add_argument("--only", nargs="*", help="run only these lines (module:config; config:test for traces)")
    p.add_argument("--archive", metavar="DIR", help="the jar archive (default: [tlaplus] archive of the lab space)")
    p.add_argument("--java-home", metavar="DIR", help="the JDK (default: [tlaplus] java_home of the lab space)")
    p.add_argument("--no-selftest", action="store_true", help="skip the selftest (the run is not evidence)")
    p.add_argument("--dry-run", action="store_true", help="check and list the lines, do not run TLC")
    p.add_argument("--role", choices=importer.ROLES, help="the role of the run in the run list (default: by the "
                   "rules of importer.assign_role)")
    p.add_argument("--reason", help="the reason of a role other than evidence")
    p.add_argument("--campaign", help="the id of the campaign that starts the run; it holds the TLC lock")
    p.add_argument("--warn-as-error", action="store_true", help="stop if the design lint finds a problem")
    args = p.parse_args(argv)

    exp_path = Path(args.experiment).resolve()
    exp = yaml.safe_load(exp_path.read_text())
    try:
        schema.check("experiment", exp, exp_path, KIND.schema_prefix)
    except schema.SchemaError as e:
        fail(str(e))
    tool = exp["tool"]
    if tool not in ("tlc", "traces"):
        fail(f"the experiment {exp['name']} has the tool {tool!r}: this run tool runs tlc and traces")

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

    try:
        archive, java_home = tools.resolve(lab, args.archive, args.java_home)
        want = tools.pin(repo)
        jar = tools.check_jar(archive, want)
        java_version, java_runtime = tools.java_info(java_home)
    except tools.ToolError as e:
        fail(str(e))
    jobs, heap, budget = limits(exp) if tool == "tlc" else (1, DEFAULT_HEAP, None)
    suite, list_name = suite_of(exp) if tool == "tlc" else (None, Path(exp["list"]).stem)

    points = KIND.points(exp)
    design_ids = [pt["id"] for pt in points]
    if args.only:
        unknown = [i for i in args.only if i not in design_ids]
        if unknown:
            fail(f"no such lines: {', '.join(unknown)}")
        points = [pt for pt in points if pt["id"] in args.only]
    if not points:
        fail("no lines to run")
    out = Path(args.out).resolve()
    print(f"safety {rev[:12]}  {tool}  list {exp['list']}  {len(points)} lines  jar {want[:12]}  {java_version}",
          flush=True)
    if args.dry_run:
        for pt in points:
            print(f"  {pt['id']}")
        return 0

    # 2. The TLC lock (a campaign has it), the output folder and the pinned ref.
    cid = None
    if lab and not args.campaign:
        cid = f"manual-{os.getpid()}"
        try:
            engine.take_lock(lab, cid, [LOCK_KEY], tlacampaign.RESOURCE)
        except CampaignError as e:
            fail(str(e))
    try:
        run_one(args, exp, exp_path, repo, rev, lab, tool, jar, java_home, java_version, java_runtime, want,
                jobs, heap, budget, suite, list_name, points, design_ids, out)
    finally:
        if cid:
            engine.drop_lock(lab, cid)
    return 0


def run_one(args, exp, exp_path, repo, rev, lab, tool, jar, java_home, java_version, java_runtime, want,
            jobs, heap, budget, suite, list_name, points, design_ids, out):
    started = datetime.datetime.now(datetime.timezone.utc)
    run_dir = runner.run_folder(out, exp["name"], started)
    runner.pin_run(KIND, repo, rev, exp["name"], run_dir.name)
    own_home = tempfile.mkdtemp(prefix="tlc-home-") if lab is None else None
    home = tools.prepare_home(Path(own_home) if own_home else lab.folder / ".lab" / tools.HOME_NAME)
    tmp = run_dir / "tmp"
    selection = [pt["id"] for pt in points] if args.only else []
    order = [pt["id"] for pt in points]
    state = {"step": "start", "log": None}
    results = run_dir / "results.txt"

    def body():
        rec = subject.record(rev, exp, repo)
        write_json(run_dir / "subject.json", rec)
        write_json(run_dir / "job.json", {
            "run_id": run_dir.name, "tool": tool, "mode": "pinned", "revision": rev, "branch": None,
            "diff_sha256": None, "list": list_name, "workers": 1, "jobs": jobs, "memory": heap,
            "mem_budget": budget, "gc_threads": GC_THREADS, "nice": NICE, "selftest": not args.no_selftest,
            "selection": selection, "order": order, "runner": "scripts/probatrix/tlaplus/run.py",
            "submitted": started.isoformat()})
        meta = run_dir / "meta.env"
        meta.write_text(f"host={platform.node()}\nstart={datetime.datetime.now().astimezone().isoformat(timespec='seconds')}\n")

        def add_meta(**kw):
            with open(meta, "a") as f:
                f.writelines(f"{k}={v}\n" for k, v in kw.items())

        add_meta(jar=jar, jar_sha256=tools.sha256_file(jar), java_version=java_version, java_runtime=java_runtime,
                 mem_total_kb=meminfo("MemTotal"), mem_available_kb=meminfo("MemAvailable"))
        tmp.mkdir()
        env = tools.java_env(java_home, home, tmp, GC_THREADS, heap=heap if tool == "traces" else None)
        env.update(TLA2TOOLS=str(jar))
        # The variables of the caller do not change the run: no filter of the runs (TLC_FOLDER, TLC_TAGS,
        # TLC_EXCLUDE_TAGS), no other limits, no progress lines and no colors in results.txt.
        for k in ("TLC_SUITE", "TLC_FOLDER", "TLC_TAGS", "TLC_EXCLUDE_TAGS", "TLC_PROGRESS", "TLC_COLOR",
                  "TLC_WORKERS", "TLC_JOBS", "TLC_HEAP", "TLC_MEM_BUDGET", "TLC_OUT"):
            env.pop(k, None)
        stop = threading.Event()
        sampler = threading.Thread(target=sample_rss, args=(run_dir, run_dir / "rss.txt", stop), daemon=True)
        sampler.start()
        status = 2
        try:
            tooldir = repo / TOOLS_DIR
            if not args.no_selftest:
                state.update(step="selftest", log=results)
                runner.check_unchanged(repo, rev)
                st = run_step([tooldir / "run_tlc.sh"], {**env, "TLC_SUITE": "selftest", "TLC_WORKERS": "1",
                              "TLC_JOBS": "1", "TLC_HEAP": SELFTEST_HEAP, "TLC_OUT": run_dir / "selftest"},
                              results, "selftest")
                add_meta(selftest_status=st)
                if st != 0:
                    fail(f"the selftest of TLC failed (status {st}), no model runs")
            state.update(step=tool, log=results)
            runner.check_unchanged(repo, rev)
            if tool == "tlc":
                status = run_step([tooldir / "run_tlc.sh", *selection], {
                    **env, "TLC_SUITE": suite, "TLC_TAGS": ",".join(exp.get("tags", ())),
                    "TLC_EXCLUDE_TAGS": ",".join(exp.get("exclude_tags", ())), "TLC_WORKERS": "1", "TLC_JOBS": str(jobs),
                    "TLC_HEAP": heap, "TLC_MEM_BUDGET": budget, "TLC_OUT": run_dir / "out"},
                    results, suite)
            else:
                names = [i.replace(":", "/", 1) for i in selection]
                status = run_step([sys.executable, tooldir / "check_traces.py", "check", *names],
                                  {**env, "TLC_OUT": run_dir / "out"}, results, "traces")
            runner.check_unchanged(repo, rev)
        finally:
            stop.set()
            sampler.join(timeout=RSS_SECONDS + 5)
            for d in ("out/states", "out/tmp", "selftest/states", "selftest/tmp", "tmp"):
                shutil.rmtree(run_dir / d, ignore_errors=True)
            add_meta(end=datetime.datetime.now().astimezone().isoformat(timespec="seconds"), status=status)
        if status not in (0, 1):
            fail(f"the run of the lines stopped with status {status}: see {results}")
        if not (run_dir / "out" / "results.tsv").is_file():
            fail("the run made no out/results.tsv")

    try:
        stop_on_run_error(runner.guarded, KIND, run_dir, exp["name"], state, body)
    finally:
        if own_home:
            shutil.rmtree(own_home, ignore_errors=True)
    digest = runner.finish(run_dir)

    # 3. The role, the run.json, the run list: the rules of the import.
    raw = tlc.Raw(run_dir)
    lines = importer.check_lines(raw, exp)
    current = subject.record(rev, exp, repo)
    role, reason = importer.assign_role(json.loads((run_dir / "subject.json").read_text()), current, raw, lines, exp)
    if args.role:
        role, reason = args.role, args.reason or reason
    if role != "evidence" and not reason:
        fail(f"the role {role} needs a reason (--reason)")
    print(f"role {role}" + (f": {reason}" if reason else ""), flush=True)
    for d in importer.describe_lines(lines, exp):
        print(f"  {d}", flush=True)
    unexpected = [tlc.point_id(r) for r in raw.rows if r["verdict"] != "as expected"]
    if unexpected:
        print(f"{len(unexpected)} lines gave another result than expected: {', '.join(unexpected[:5])}"
              f"{' ...' if len(unexpected) > 5 else ''}", flush=True)
    run_id = f"{exp['name']}/{run_dir.name}"
    made_by = {"tool": KIND.tool, "safety_rev": rev}
    jsonout.write(run_dir.parent / f"{run_dir.name}.run.json", tlc.run_json(run_dir, run_id, digest, made_by, exp_path))
    if runner.in_instance(out):
        stop_on_run_error(runner.add_to_run_list, out, run_dir, add_run, ValueError,
                          role=role, reason=reason, campaign=args.campaign)


def add_run(folder, run_dir, role="evidence", reason=None, campaign=None):
    """Add the run to the run list of the instance folder; return the run id."""
    return toolkind.add_run(folder, run_dir, role=role, reason=reason, campaign=campaign)


if __name__ == "__main__":
    sys.exit(main())
