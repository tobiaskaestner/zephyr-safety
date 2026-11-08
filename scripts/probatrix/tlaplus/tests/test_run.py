# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The run tool run.py with a fake run_tlc.sh, a fake check_traces.py and a fake java, in a small git repo that is
the safety repo. The repo has the committed fakes at the real paths of the tools, so no override is needed. TLC
never runs here: the real end-to-end check runs on the lab host."""

import hashlib
import json
import os
import stat
import subprocess
import time
from pathlib import Path

import pytest
import yaml

from probatrix.benchmarks.studylib import lab as labmod
from probatrix.core import campaign as engine
from probatrix.core import config, layout, seal
from probatrix.tlaplus import campaign, importer, run, tlc
from probatrix.tlaplus.tests.mcfake import to_yaml, write_mc

JAR = b"fake jar\n"
PIN = hashlib.sha256(JAR).hexdigest()
MC_LIST = "A default pass states=1 depth=1\nB default pass\nB other fail:Inv_X\n"
TRACE_LIST = "# traces\ndefault test_a accept\ndefault test_b empty\npoll test_c reject\n"
SELFTEST_LIST = "S default pass\n"
HEADER = ("module\tconfig\texpected\tresult\tverdict\tviolated\tdistinct\tdepth\ttrace\tlasso\tcollision_calculated\t"
          "collision_actual\tseconds\tworkers\theap\n")

FAKE_RUN_TLC = r"""#!/usr/bin/env bash
set -u
spec=$(cd "$(dirname "$0")/../../spec/tla" && pwd)
suite=${TLC_SUITE:-mc}; tags=${TLC_TAGS:-}; exclude=${TLC_EXCLUDE_TAGS:-}
dir=$spec/verification/$suite; [ "$suite" = selftest ] && dir=$(dirname "$0")/selftest
out=$TLC_OUT
mkdir -p "$out/states/x" "$out/tmp/x"
echo "x" > "$out/states/x/big"
echo "run_tlc suite=$suite workers=$TLC_WORKERS jobs=$TLC_JOBS heap=${TLC_HEAP:-} budget=${TLC_MEM_BUDGET:-} nice=$(nice) args=[$*]"
echo "filter=[${TLC_FOLDER:-}/${TLC_TAGS:-}/${TLC_EXCLUDE_TAGS:-}/${TLC_PROGRESS:-}/${TLC_COLOR:-}]"
echo "java=$(command -v java) tla2tools=$TLA2TOOLS opts=$JAVA_TOOL_OPTIONS"
[ "$suite" = selftest ] && [ -n "${FAKE_SELFTEST_STATUS:-}" ] && exit "$FAKE_SELFTEST_STATUS"
[ -n "${FAKE_TOUCH_REPO:-}" ] && echo "# changed" >> "$spec/verification/mc/m/mc.yaml"
printf 'module\tconfig\texpected\tresult\tverdict\tviolated\tdistinct\tdepth\ttrace\tlasso\tcollision_calculated\tcollision_actual\tseconds\tworkers\theap\n' > "$out/results.tsv"
while read -r m c e rest; do
	case "$m" in ''|'#'*) continue ;; esac
	if [ $# -gt 0 ]; then ok=; for a in "$@"; do [ "$a" = "$m:$c" ] && ok=1; done; [ -n "$ok" ] || continue; fi
	res=$e; v="as expected"
	[ -n "${FAKE_WRONG:-}" ] && [ "$m:$c" = "$FAKE_WRONG" ] && { res=pass; v=UNEXPECTED; }
	printf '%s\t%s\t%s\t%s\t%s\t-\t5\t3\t-\t-\t1.0E-20\t-\t0.5\t1\t2g\n' "$m" "$c" "$e" "$res" "$v" >> "$out/results.tsv"
	echo log > "$out/${m}_${c}.log"
done < <(python3 "$(dirname "$0")/mc_runs.py" lines "$dir" $(for t in ${tags//,/ }; do echo --tag "$t"; done) \
	$(for t in ${exclude//,/ }; do echo --exclude-tag "$t"; done))
[ "$suite" = selftest ] && exit 0
exit "${FAKE_STATUS:-0}"
"""
FAKE_CHECK_TRACES = r"""#!/usr/bin/env python3
import os, sys
from pathlib import Path
spec = Path(__file__).resolve().parents[2] / "spec" / "tla" / "verification"
out = Path(os.environ["TLC_OUT"])
out.mkdir(parents=True, exist_ok=True)
print("check_traces", sys.argv[1:], os.environ["TLA2TOOLS"], os.environ["JAVA_TOOL_OPTIONS"])
rows = ["trace\texpected\tresult\tverdict\tevents\tdistinct\tdepth\tseconds"]
for line in (spec / "trace" / "expected.txt").read_text().splitlines():
    f = line.split()
    if len(f) < 3 or f[0].startswith("#"):
        continue
    key = f"{f[0]}/{f[1]}"
    if sys.argv[2:] and key not in sys.argv[2:]:
        continue
    res = "accept" if f[2] == "reject" and os.environ.get("FAKE_TRACE_WRONG") else f[2]
    rows.append("\t".join([key, f[2], res, "as expected" if res == f[2] else "UNEXPECTED", "4", "-" if f[2] == "empty" else "12", "-" if f[2] == "empty" else "6", "0.3"]))
    (out / f"{f[0]}__{f[1]}.log").write_text("log\n")
(out / "results.tsv").write_text("\n".join(rows) + "\n")
sys.exit(0)
"""
FAKE_JAVA = """#!/bin/sh
echo 'Picked up JAVA_TOOL_OPTIONS: -Dx' >&2
echo 'openjdk version "25.0.5" (fake)' >&2
echo 'Fake Runtime Environment' >&2
"""


def sh(*cmd, cwd):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *cmd], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


def script(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def experiment(name, tool, list_, subject, **kw):
    return {"name": name, "tool": tool, "list": list_, "subject": subject,
            "tools": ["scripts/tla/run_tlc.sh", "scripts/tla/tla2tools.sha256", "scripts/tla/selftest"], **kw}


@pytest.fixture
def world(tmp_path, monkeypatch):
    """repo (git, clean: the fakes, the lists, the design), the archive with the fake jar, a fake JDK."""
    repo = tmp_path / "repo"
    tla = repo / "spec" / "tla"
    for name, text in (("verification/trace/expected.txt", TRACE_LIST), ("lib/A.tla", "a"), ("kernel/B.tla", "b")):
        (tla / name).parent.mkdir(parents=True, exist_ok=True)
        (tla / name).write_text(text)
    write_mc(repo, MC_LIST, folder="m")
    tools = repo / "scripts" / "tla"
    (tools / "selftest").mkdir(parents=True)
    (tools / "selftest" / "mc.yaml").write_text(to_yaml(SELFTEST_LIST))
    (tools / "selftest" / "S.tla").write_text("---- MODULE S ----\n====\n")
    (tools / "selftest" / "S_default.cfg").write_text("")
    (tools / "tla2tools.sha256").write_text(f"{PIN}  tla2tools.jar\n")
    script(tools / "run_tlc.sh", FAKE_RUN_TLC)
    script(tools / "check_traces.py", FAKE_CHECK_TRACES)
    design = repo / "design"
    (design).mkdir()
    (design / "study.yaml").write_text(yaml.safe_dump({"name": "top", "kind": "tlaplus", "question": "q",
                                                       "experiments": ["mc", "tr"]}))
    for d, e in (("ex-mc", experiment("mc", "tlc", "spec/tla/verification/mc",
                                      ["spec/tla/lib", "spec/tla/verification/mc"])),
                 ("ex-tr", experiment("tr", "traces", "spec/tla/verification/trace/expected.txt",
                                      ["spec/tla/lib", "spec/tla/verification/trace"]))):
        (design / d).mkdir()
        (design / d / "experiment.yaml").write_text(yaml.safe_dump(e))
        (design / d / "experiment.md").write_text("x")
    sh("init", "-q", cwd=repo)
    sh("add", "-A", cwd=repo)
    sh("commit", "-q", "-m", "one", cwd=repo)
    archive = tmp_path / "archive"
    jar = archive / "tla2tools" / f"sha256-{PIN}" / "tla2tools.jar"
    jar.parent.mkdir(parents=True)
    jar.write_bytes(JAR)
    jdk = tmp_path / "jdk"
    script(jdk / "bin/java", FAKE_JAVA)
    monkeypatch.chdir(tmp_path)                           # no lab space
    for k in list(os.environ):
        if k.startswith(("FAKE_", "TLC_")):
            monkeypatch.delenv(k)
    project = config.Project.at(repo, design_root=design, roots=(config.Root(design, "tlaplus"),))
    with config.use(project):
        yield {"repo": repo, "tmp": tmp_path, "design": design, "archive": archive, "jdk": jdk, "jar": jar}


def go(world, exp="ex-mc", *extra, out="out", tools=True):
    args = [str(world["design"] / exp / "experiment.yaml"), "--out", str(world["tmp"] / out)]
    if tools:
        args += ["--archive", str(world["archive"]), "--java-home", str(world["jdk"])]
    return run.main([*args, *extra])


def run_dir(world, out="out", exp="mc"):
    (d,) = [p for p in (world["tmp"] / out / exp).iterdir() if p.is_dir()]
    return d


def role_of(rd):
    return json.loads((rd.parent / f"{rd.name}.run.json").read_text())["run"]


def stopped(world, capsys, *a, **kw):
    with pytest.raises(SystemExit) as e:
        go(world, *a, **kw)
    return str(e.value.code)


# ------------------------------------------------------------ an evidence run
def test_a_model_run_is_an_evidence_run_with_the_raw_layout(world, capsys):
    assert go(world) == 0
    rd = run_dir(world)
    assert "role evidence" in capsys.readouterr().out
    assert seal.seal_path(rd).exists()
    names = {p.relative_to(rd).as_posix() for p in rd.rglob("*") if p.is_file()}
    assert {"job.json", "meta.env", "results.txt", "subject.json", "out/results.tsv", "out/A_default.log",
            "selftest/results.tsv", "selftest/S_default.log"} <= names
    assert not any(n.startswith(("tmp/", "out/states", "out/tmp", "selftest/states")) for n in names)
    run_json = role_of(rd)
    assert run_json["evidence"] is True and run_json["tool"] == "tlc" and run_json["workers"] == 1
    raw = tlc.Raw(rd)
    assert tlc.evidence_of(raw) == (True, [])
    assert [tlc.point_id(r) for r in raw.rows] == ["A:default", "B:default", "B:other"]
    job = json.loads((rd / "job.json").read_text())
    assert (job["mode"], job["workers"], job["jobs"], job["memory"], job["mem_budget"], job["selftest"],
            job["list"], job["revision"]) == ("pinned", 1, 6, "2g", "20g", True, "mc",
                                              sh("rev-parse", "HEAD", cwd=world["repo"]))
    meta = tlc.read_meta((rd / "meta.env").read_text())
    assert meta["jar_sha256"] == PIN and meta["selftest_status"] == "0" and meta["status"] == "0"
    assert meta["java_version"] == 'openjdk version "25.0.5" (fake)' and "end" in meta and "host" in meta
    assert json.loads((rd / "subject.json").read_text())["jar_pin"] == PIN


def test_the_tool_runs_selftest_first_with_one_worker_and_then_the_lines(world):
    go(world)
    text = (run_dir(world) / "results.txt").read_text()
    st, mc = text.index("== selftest"), text.index("== mc")
    assert st < mc
    assert "suite=selftest workers=1 jobs=1 heap=512m" in text[st:mc]
    assert "suite=mc workers=1 jobs=6 heap=2g budget=20g nice=10 args=[]" in text[mc:]
    assert f"tla2tools={world['jar']}" in text and f"java={world['jdk']}/bin/java" in text
    assert "-XX:ParallelGCThreads=2" in text and "-Djava.io.tmpdir=" in text and "-Duser.home=" in text


def test_the_filters_of_the_caller_do_not_reach_run_tlc(world, monkeypatch):
    """An evidence run has all runs of its selection and a plain results.txt: TLC_FOLDER, TLC_TAGS, TLC_EXCLUDE_TAGS,
    TLC_PROGRESS and TLC_COLOR of the shell do not reach run_tlc.sh."""
    for k, v in (("TLC_FOLDER", "m"), ("TLC_TAGS", "x"), ("TLC_EXCLUDE_TAGS", "slow"), ("TLC_PROGRESS", "1"),
                 ("TLC_COLOR", "always")):
        monkeypatch.setenv(k, v)
    go(world)
    text = (run_dir(world) / "results.txt").read_text()
    assert text.count("filter=[////]") == 2 and "slow" not in text and "always" not in text


def test_the_limits_come_from_the_experiment(world):
    path = world["design"] / "ex-mc" / "experiment.yaml"
    d = yaml.safe_load(path.read_text())
    d["resources"] = {"jobs": 3, "heap": "4g", "mem_budget": "9g"}
    path.write_text(yaml.safe_dump(d))
    sh("add", "-A", cwd=world["repo"])
    sh("commit", "-q", "-m", "limits", cwd=world["repo"])
    go(world)
    assert "jobs=3 heap=4g budget=9g" in (run_dir(world) / "results.txt").read_text()
    job = json.loads((run_dir(world) / "job.json").read_text())
    assert (job["jobs"], job["memory"], job["mem_budget"]) == (3, "4g", "9g")


def test_the_tags_of_the_experiment_reach_run_tlc(world):
    path = world["design"] / "ex-mc" / "experiment.yaml"
    d = yaml.safe_load(path.read_text())
    d["exclude_tags"] = ["slow", "big"]
    path.write_text(yaml.safe_dump(d))
    sh("add", "-A", cwd=world["repo"])
    sh("commit", "-q", "-m", "tags", cwd=world["repo"])
    go(world)
    text = (run_dir(world) / "results.txt").read_text()
    assert text.count("filter=[////]") == 1 and "filter=[//slow,big//]" in text     # the selftest has no tags
    assert json.loads((run_dir(world) / "job.json").read_text())["list"] == "mc-big,slow"
    assert role_of(run_dir(world))["evidence"] is True


def test_more_than_8_jobs_is_not_allowed(world):
    assert run.limits({"resources": {"jobs": 8}})[0] == 8
    with pytest.raises(SystemExit, match="at most 8 jobs"):
        run.limits({"resources": {"jobs": 9}})
    with pytest.raises(SystemExit, match="not a size"):
        run.limits({"resources": {"heap": "lots"}})


def test_the_run_is_pinned_by_a_ref(world):
    go(world)
    refs = sh("for-each-ref", "refs/tlaplus/run", cwd=world["repo"])
    assert f"refs/tlaplus/run/mc/{run_dir(world).name}" in refs


# ------------------------------------------------------------ the role
def test_a_run_without_selftest_is_historical(world, capsys):
    go(world, "ex-mc", "--no-selftest")
    rd = run_dir(world)
    assert role_of(rd)["evidence"] is False
    assert "role historical: not an evidence run: no selftest" in capsys.readouterr().out


def test_a_run_of_some_lines_is_historical_and_runs_only_these(world, capsys):
    go(world, "ex-mc", "--only", "B:default")
    rd = run_dir(world)
    out = capsys.readouterr().out
    assert "role historical: 2 lines of the design that the run lacks" in out
    assert "args=[B:default]" in (rd / "results.txt").read_text().split("== mc")[1]
    assert json.loads((rd / "job.json").read_text())["selection"] == ["B:default"]
    assert [tlc.point_id(r) for r in tlc.Raw(rd).rows] == ["B:default"]


def test_an_unknown_line_stops_the_run(world, capsys):
    assert "no such lines: X:y" in stopped(world, capsys, "ex-mc", "--only", "X:y")


def test_a_line_with_another_result_is_a_finding_not_a_failed_run(world, capsys, monkeypatch):
    monkeypatch.setenv("FAKE_WRONG", "A:default")
    monkeypatch.setenv("FAKE_STATUS", "1")
    assert go(world) == 0
    rd = run_dir(world)
    out = capsys.readouterr().out
    assert "role evidence" in out and "1 lines gave another result than expected: A:default" in out
    assert seal.seal_path(rd).exists() and role_of(rd)["evidence"] is True
    assert tlc.Raw(rd).rows[0]["verdict"] == "UNEXPECTED"


def test_role_and_reason_can_be_set(world, capsys):
    go(world, "ex-mc", "--role", "excluded", "--reason", "a test")
    assert "role excluded: a test" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="needs a reason"):
        go(world, "ex-mc", "--role", "excluded", out="o2")


# ------------------------------------------------------------ the pre-flight
def test_no_key_and_no_option_is_a_clear_error(world, capsys):
    msg = stopped(world, capsys, "ex-mc", tools=False)
    assert "no [tlaplus] archive" in msg and "add the line 'archive = <path>'" in msg


def test_the_lab_keys_are_read(world, monkeypatch):
    lab = world["tmp"] / "lab"
    (lab / ".lab").mkdir(parents=True)
    (lab / ".lab/config").write_text(f"[lab]\nid = x\n[design]\nrepo = {world['repo']}\n[tlaplus]\n"
                                     f"archive = {world['archive']}\njava_home = {world['jdk']}\n")
    monkeypatch.chdir(lab)
    assert go(world, tools=False) == 0
    meta = tlc.read_meta((run_dir(world) / "meta.env").read_text())
    assert meta["jar"] == str(world["jar"])
    (lab / ".lab/config").write_text(f"[lab]\nid = x\n[design]\nrepo = {world['repo']}\n[tlaplus]\n"
                                     f"archive = {world['archive']}\n")
    with pytest.raises(SystemExit, match=r"no \[tlaplus\] java_home in .*config"):
        go(world, tools=False, out="o2")


def test_a_missing_jar_and_a_wrong_jar_stop_the_run(world, capsys):
    world["jar"].chmod(0o644)
    world["jar"].write_bytes(b"other")
    assert "has the hash" in stopped(world, capsys)
    world["jar"].unlink()
    assert "no archived jar with the hash" in stopped(world, capsys)
    assert not (world["tmp"] / "out").exists()


def test_a_missing_java_stops_the_run(world, capsys):
    (world["jdk"] / "bin/java").unlink()
    assert "java" in stopped(world, capsys)


def test_a_dirty_repo_stops_the_run(world, capsys):
    (world["repo"] / "spec/tla/lib/A.tla").write_text("changed")
    assert "is dirty" in stopped(world, capsys)


def test_the_repo_must_not_change_during_the_run(world, capsys, monkeypatch):
    monkeypatch.setenv("FAKE_TOUCH_REPO", "1")
    assert "changed during the run" in stopped(world, capsys)
    (failed,) = (world["tmp"] / "out" / "mc").glob("*.failed.json")
    assert json.loads(failed.read_text())["step"] == "tlc"


def test_a_failed_selftest_leaves_a_failed_record_and_no_seal(world, capsys, monkeypatch):
    monkeypatch.setenv("FAKE_SELFTEST_STATUS", "1")
    assert "the selftest of TLC failed (status 1)" in stopped(world, capsys)
    rd = run_dir(world)
    assert not seal.seal_path(rd).exists()
    (failed,) = (world["tmp"] / "out" / "mc").glob("*.failed.json")
    rec = json.loads(failed.read_text())
    assert rec["step"] == "selftest" and rec["format"] == "tlaplus-failed/1"
    assert tlc.read_meta((rd / "meta.env").read_text())["selftest_status"] == "1"
    assert not (rd / "selftest" / "states").exists()


def test_a_setup_error_of_run_tlc_fails_the_run(world, capsys, monkeypatch):
    monkeypatch.setenv("FAKE_STATUS", "2")
    assert "stopped with status 2" in stopped(world, capsys)


def test_a_tool_other_than_tlc_and_traces_has_no_run_tool(world, capsys):
    path = world["design"] / "ex-mc" / "experiment.yaml"
    d = yaml.safe_load(path.read_text())
    d.update(tool="apalache")
    path.write_text(yaml.safe_dump(d))
    sh("add", "-A", cwd=world["repo"])
    sh("commit", "-q", "-m", "apalache", cwd=world["repo"])
    assert "runs tlc and traces" in stopped(world, capsys)


def test_the_dry_run_makes_nothing(world, capsys):
    assert go(world, "ex-mc", "--dry-run") == 0
    out = capsys.readouterr().out
    assert "A:default" in out and "B:other" in out and not (world["tmp"] / "out").exists()


# ------------------------------------------------------------ the trace check
def test_a_trace_run_has_the_raw_layout_and_the_adapter_reads_it(world, capsys):
    assert go(world, "ex-tr", out="o", ) == 0
    rd = run_dir(world, "o", "tr")
    text = (rd / "results.txt").read_text()
    assert text.index("== selftest") < text.index("== traces")
    assert "check_traces ['check', '-Xmx" not in text and f"check_traces ['check'] {world['jar']}" in text
    assert "-Xmx2g" in text                                   # check_traces.py has no heap option
    names = {p.relative_to(rd).as_posix() for p in rd.rglob("*") if p.is_file()}
    assert {"out/results.tsv", "out/default__test_a.log", "selftest/results.tsv"} <= names
    run_json = role_of(rd)
    assert run_json["tool"] == "traces" and run_json["evidence"] is True and run_json["list"] == "expected"
    assert "role evidence" in capsys.readouterr().out
    raw = tlc.Raw(rd)
    assert [tlc.point_id(r) for r in raw.rows] == ["default:test_a", "default:test_b", "poll:test_c"]
    app = tlc.app_json(rd, "tlc", "tr/x", "d", {})
    v = {p["point"]: p["reps"][0]["values"] for p in app["points"]}
    assert v["default:test_a"]["verdict"] == "accept" and v["default:test_a"]["states"] == 12
    assert v["default:test_a"]["depth"] == 6 and v["default:test_a"]["events"] == 4
    assert v["default:test_b"]["verdict"] == "empty" and "states" not in v["default:test_b"]
    assert v["poll:test_c"]["seconds"] == 0.3 and v["poll:test_c"]["evidence"] is True


def test_a_trace_run_of_some_lines_passes_the_trace_names(world):
    go(world, "ex-tr", "--only", "poll:test_c", out="o")
    rd = run_dir(world, "o", "tr")
    assert "check_traces ['check', 'poll/test_c']" in (rd / "results.txt").read_text()
    assert role_of(rd)["evidence"] is True
    assert [tlc.point_id(r) for r in tlc.Raw(rd).rows] == ["poll:test_c"]


def test_the_import_finds_the_trace_experiment_by_the_tool(world):
    design = importer.Design(world["design"])
    assert importer.experiment_of(design, {"list": "mc"}).name == "mc"
    assert importer.experiment_of(design, {"list": "expected", "tool": "traces"}).name == "tr"


# ------------------------------------------------------------ instance and lock
def make_lab(world, monkeypatch):
    lab = world["tmp"] / "lab"
    (lab / ".lab").mkdir(parents=True)
    (lab / ".lab/config").write_text(f"[lab]\nid = x\n[design]\nrepo = {world['repo']}\n[tlaplus]\n"
                                     f"archive = {world['archive']}\njava_home = {world['jdk']}\n")
    monkeypatch.chdir(lab)
    return labmod.Lab(lab)


def instance(world, lab):
    results = lab.folder / "results" / "top"
    folder = importer.ensure_instances(importer.Design(world["design"]), results, "")
    return folder


def test_a_run_into_an_instance_is_in_its_run_list(world, monkeypatch):
    lab = make_lab(world, monkeypatch)
    folder = instance(world, lab)
    go(world, "ex-mc", "--campaign", "C1", out=str(folder), tools=False)
    (entry,) = layout.load_instance(folder)["runs"]
    assert entry["role"] == "evidence" and entry["campaign"] == "C1" and entry["id"].startswith("mc/")
    assert entry["digest"] == seal.digest(folder / "ex-mc" / entry["id"].split("/")[1])


def test_a_manual_run_takes_the_tlc_lock_and_a_campaign_run_does_not(world, monkeypatch, capsys):
    lab = make_lab(world, monkeypatch)
    engine.take_lock(lab, "other", [campaign.LOCK_KEY], campaign.RESOURCE)
    try:
        assert "the campaign other runs on host" in stopped(world, capsys, "ex-mc", out="m1", tools=False)
        assert go(world, "ex-mc", "--campaign", "C1", out="m2", tools=False) == 0
    finally:
        engine.drop_lock(lab, "other")
    assert go(world, "ex-mc", out="m3", tools=False) == 0
    assert engine.lock_holder(lab, campaign.RESOURCE) is None


# ------------------------------------------------------------ the peak memory
def test_the_sampler_reads_vmhwm_of_the_tlc_processes_of_the_run(tmp_path):
    import threading
    proc = tmp_path / "proc"
    for pid, meta in (("11", "/runs/r1/out/states/A_default"), ("12", "/runs/other/out/states/B_default")):
        (proc / pid).mkdir(parents=True)
        (proc / pid / "cmdline").write_bytes(b"\0".join([b"java", b"-metadir", meta.encode(), b"-config", b"x"]) + b"\0")
        (proc / pid / "status").write_text("Name:\tjava\nVmHWM:\t 2048 kB\n")
    (proc / "13").mkdir()
    (proc / "13/cmdline").write_bytes(b"bash\0")
    (proc / "13/status").write_text("VmHWM:\t 1 kB\n")
    (proc / "self").mkdir()
    stop = threading.Event()
    out = tmp_path / "rss.txt"
    t = threading.Thread(target=run.sample_rss, args=("/runs/r1", out, stop, 0.01, str(proc)))
    t.start()
    for _ in range(100):
        if out.exists():
            break
        time.sleep(0.01)
    stop.set()
    t.join()
    lines = [ln.split() for ln in out.read_text().splitlines()]
    assert lines and all(ln[1:] == ["A_default", "2048"] for ln in lines)


def test_the_lab_keys_have_a_property(tmp_path):
    (tmp_path / ".lab").mkdir()
    (tmp_path / ".lab/config").write_text("[lab]\nid = x\n[tlaplus]\narchive = a/b\njava_home = /j\n")
    lab = labmod.Lab(tmp_path)
    assert lab.tlaplus_archive == tmp_path / "a/b" and lab.tlaplus_java_home == Path("/j")
    (tmp_path / ".lab/config").write_text("[lab]\nid = x\n")
    assert labmod.Lab(tmp_path).tlaplus_archive is None
