# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The run tool run.py, with a fake twister, a fake mutants.py, fake cbmc and goto-cc, and a small git repo as the
safety repo and as the Zephyr tree. The real tools run in the end-to-end check of the work stream (not here)."""

import json
import os
import stat
import subprocess
import sys

import pytest
import yaml

from probatrix.benchmarks import trees as trees_mod
from probatrix.cbmc import adapter, review, run
from probatrix.cbmc import kind as kindmod
from probatrix.core import config, layout, seal
from probatrix.core.design import Design

K = kindmod.KIND
CONFIGS = "give poll lp64 rtc -\ngive poll lp64 nortc z_impl_k_sem_give.overflow.1\n"
PROBES = "give poll lp64 rtc Reach: a\ngive poll lp64 nortc Reach: a\ngive poll lp64 nortc Reach: b\n"
MUTANTS = f"m_a give {'a' * 40} killed\nm_b take {'a' * 40} survived\n"
FAKE_TWISTER = """#!/usr/bin/env python3
# A fake twister: writes the CBMC results of the scenarios (-s) into the output folder (-O).
import os, sys
a = sys.argv[1:]
out = a[a.index("-O") + 1]
scenarios = [a[i + 1] for i, x in enumerate(a) if x == "-s"]
os.makedirs(out, exist_ok=True)
open(os.path.join(out, "env.txt"), "w").write("|".join([os.environ["ZEPHYR_BASE"], os.getcwd(),
    os.environ["ZEPHYR_SDK_INSTALL_DIR"], os.environ.get("ZEPHYR_TOOLCHAIN_VARIANT", "")]))
open(os.path.join(out, "argv.txt"), "w").write(" ".join(a))
for sc in scenarios:
    for fn in ("give", "take"):
        for rtc in ("rtc", "nortc"):
            for reach in ("", "-reach"):
                d = os.path.join(out, "unit_testing", "tests/kernel/unit/sem", sc, "cbmc", "original", f"{fn}-{rtc}{reach}")
                os.makedirs(d)
                res, txt = [], []
                def add(pid, text, status):
                    res.append({"property": pid, "description": text, "status": status})
                    txt.append(f"[{pid}] line 1 {text}: {status}")
                if reach:
                    add("harness_give.assertion.1", "Reach: a", "FAILURE")
                    if rtc == "nortc":
                        add("harness_give.assertion.2", "Reach: b", "FAILURE")
                if fn == "give" and rtc == "nortc":
                    add("z_impl_k_sem_give.overflow.1", "overflow", "FAILURE")
                add("harness_give.assertion.9", "fine", "SUCCESS")
                import json
                json.dump([{"program": "fake"}, {"result": res}, {"cProverStatus": "failure"}], open(d + "/cbmc.json", "w"))
                open(d + "/cbmc.txt", "w").write("\\n".join(txt) + "\\nVERIFICATION FAILED\\n")
                open(d + "/cbmc.rc", "w").write("10\\n")
sys.exit(int(os.environ.get("FAKE_BUILD_STATUS", "0")))
"""
FAKE_MUTANTS = """#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
out = a[a.index("--out") + 1]
for n in a[a.index("--out") + 2:]:
    os.makedirs(f"{out}/{n}", exist_ok=True)
    os.makedirs(f"{out}/src", exist_ok=True)
    verdict = "survived" if n == "m_b" else "killed"
    os.makedirs(f"{out}/src/give", exist_ok=True)
    open(f"{out}/src/give/{n}.c", "w").write("int x;\\n")
    json.dump({"verdict": verdict, "killed_in": 0 if verdict == "survived" else 8, "configs": 8, "seconds": 0.1,
               "expected": "-"}, open(f"{out}/{n}/result.json", "w"))
    print(f"{n}: {verdict}")
sys.exit(int(os.environ.get("FAKE_MUTANTS_STATUS", "0")))
"""


def sh(*cmd, cwd):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *cmd], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


def script(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


@pytest.fixture
def world(tmp_path, monkeypatch):
    """repo (git, clean, with the design and the tools), a Zephyr tree (git, clean, at its pin), fake tools."""
    repo = tmp_path / "repo"
    cbmc = repo / "tests/kernel/unit/sem/cbmc"
    (repo / "scripts/probatrix/cbmc").mkdir(parents=True)
    (cbmc / "configs.txt").parent.mkdir(parents=True, exist_ok=True)
    (cbmc / "configs.txt").write_text(CONFIGS)
    (cbmc / "reach.txt").write_text(PROBES)
    (cbmc / "mutants.txt").write_text(MUTANTS)
    script(cbmc / "mutants.py", FAKE_MUTANTS)
    (repo / "scripts/probatrix/cbmc/run.py").write_text("# tool\n")
    design = repo / "design"
    (design / "ex-e").mkdir(parents=True)
    (design / "study.yaml").write_text(yaml.safe_dump({"name": "top", "kind": "cbmc", "question": "q",
                                                       "experiments": ["e"]}))

    def experiment(mode="step", **kw):
        d = {"name": "e", "mode": mode, "list": "tests/kernel/unit/sem/cbmc/configs.txt", "trees": ["ws-up"],
             "subject": ["tests/kernel/unit/sem/cbmc"], "tools": ["scripts/probatrix/cbmc/run.py"], **kw}
        (design / "ex-e" / "experiment.yaml").write_text(yaml.safe_dump(d))
        (design / "ex-e" / "experiment.md").write_text("x")
        sh("add", "-A", cwd=repo)
        sh("commit", "-q", "-m", mode, cwd=repo)

    ids = {}
    for name in review.BOUND:                             # the bound files and a review entry that covers them
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(f"// {name}\n")
        ids[name] = subprocess.run(["git", "hash-object", str(repo / name)], check=True, capture_output=True,
                                   text=True).stdout.strip()
    (repo / review.REVIEW_FILE).write_text(yaml.safe_dump({"entries": [
        {"reviewer": "Jane Doe", "date": "2026-11-02", "actions": ["KSem!Give"], "files": ids}]}))
    sh("init", "-q", cwd=repo)
    experiment()
    zephyr = tmp_path / "trees" / "ws-up" / "zephyr"
    (zephyr / "kernel").mkdir(parents=True)
    (zephyr / "kernel/sem.c").write_text("int sem;\n")
    script(zephyr / "scripts/twister", FAKE_TWISTER)
    sh("init", "-q", cwd=zephyr)
    sh("add", "-A", cwd=zephyr)
    sh("commit", "-q", "-m", "zephyr", cwd=zephyr)
    pin = sh("rev-parse", "HEAD", cwd=zephyr)
    sdk = tmp_path / "sdk"
    sdk.mkdir()
    (sdk / "sdk_version").write_text("1.0.1\n")
    bin_ = tmp_path / "bin"
    script(bin_ / "cbmc", "#!/bin/sh\necho '6.11.0 (fake)'\n")
    script(bin_ / "goto-cc", "#!/bin/sh\necho 'goto-cc 6.11.0 (fake)'\n")
    script(bin_ / "goto-instrument", "#!/bin/sh\necho 'goto-instrument 6.11.0 (fake)'\n")
    monkeypatch.setenv("PATH", f"{bin_}{os.pathsep}{os.environ['PATH']}")
    cfg = {"trees": {"ws-up": {"repos": {"zephyr": {"rev": pin, "path": "zephyr"}}}}, "root": tmp_path / "trees",
           "toolchain": {"zephyr_sdk": {"version": "1.0.1", "path": str(sdk)}}, "lab": None}
    monkeypatch.setattr(trees_mod, "load", lambda root=None, **kw: cfg)
    monkeypatch.chdir(tmp_path)                           # no lab space
    project = config.Project.at(repo, design_root=design, roots=(config.Root(design, "cbmc"),))
    with config.use(project):
        yield {"repo": repo, "zephyr": zephyr, "pin": pin, "sdk": sdk, "tmp": tmp_path, "experiment": experiment,
               "design": design, "cfg": cfg}


def go(world, *extra, out="out"):
    exp = world["design"] / "ex-e" / "experiment.yaml"
    return run.main([str(exp), "--out", str(world["tmp"] / out), *extra])


def run_dir(world, out="out", exp="e"):
    (d,) = [p for p in (world["tmp"] / out / exp).iterdir() if p.is_dir()]
    return d


# ------------------------------------------------------------ small parts
def test_the_environment_of_the_tools(monkeypatch, tmp_path):
    monkeypatch.setenv("ZEPHYR_BASE", "/other")
    monkeypatch.setenv("ZEPHYR_MODULES", "/other")
    env = run.tool_env(tmp_path / "z", tmp_path / "ws", tmp_path / "sdk", tmp_path / "b")
    assert env["ZEPHYR_BASE"] == str(tmp_path / "z") and "ZEPHYR_MODULES" not in env
    assert env["CBMC_WS"] == str(tmp_path / "ws") and env["CBMC_BUILD"] == str(tmp_path / "b")
    assert env["ZEPHYR_SDK_INSTALL_DIR"] == str(tmp_path / "sdk")
    assert "SDK_ARM_GCC" not in env
    assert env["PATH"].split(os.pathsep)[0] == os.path.dirname(sys.executable)


def test_the_zephyr_info(world):
    info = run.zephyr_info(world["zephyr"])
    assert info == {"commit": world["pin"], "sem_c_blob": sh("hash-object", "kernel/sem.c", cwd=world["zephyr"])}


def test_the_tool_version_of_a_missing_tool_is_none():
    assert run.tool_version(["no-such-tool-xyz", "--version"]) is None


def test_the_run_list_entry(world):
    out = world["tmp"] / "res" / "top"
    from probatrix.cbmc import campaign
    folder = campaign.ensure_instances(Design(world["design"]), out, "")
    rd = folder / "ex-e" / "20261101T000000Z"
    rd.mkdir(parents=True)
    (rd / "f").write_text("x")
    digest = seal.write(rd)
    assert run.add_run(folder, rd, role="evidence", campaign="c1", tree="ws-up") == "e/20261101T000000Z"
    entry = layout.load_instance(folder)["runs"][0]
    assert entry == {"id": "e/20261101T000000Z", "digest": digest, "role": "evidence", "campaign": "c1", "tree": "ws-up"}
    with pytest.raises(ValueError, match="already in the run list"):
        run.add_run(folder, rd)


# ------------------------------------------------------------ a run
def test_a_run_on_the_pinned_tree_is_an_evidence_run(world, capsys):
    assert go(world) == 0
    d = run_dir(world)
    assert sorted(p.name for p in d.iterdir()) == ["job.json", "points", "subject.json", "tools.json", "twister"]
    assert sorted(p.name for p in (d / "points").iterdir()) == ["give-poll-lp64-nortc", "give-poll-lp64-rtc"]
    assert sorted(p.name for p in (d / "points" / "give-poll-lp64-rtc").iterdir()) == ["cbmc.json", "cbmc.txt", "result.json"]
    job = json.loads((d / "job.json").read_text())
    assert job["status"] == "complete" and job["tree"]["rev"] == job["tree"]["pin"] == world["pin"]
    assert job["tree"]["local"] is False and job["repo"]["dirty"] is False and job["only"] is False
    tools = json.loads((d / "tools.json").read_text())
    assert tools["cbmc"] == "6.11.0 (fake)" and tools["goto-cc"].startswith("goto-cc 6.11.0")
    assert tools["sdk"]["version"] == "1.0.1"
    assert "arm_gcc" not in tools["sdk"]
    assert tools["host"]["arch"]
    subj = json.loads((d / "subject.json").read_text())
    assert subj["zephyr"]["commit"] == world["pin"] and "jar_pin" not in subj
    assert subj["revision"] == sh("rev-parse", "HEAD", cwd=world["repo"])
    assert "tests/kernel/unit/sem/cbmc" in subj["subject"]
    assert seal.verify(d).startswith("sha256:")
    assert (d.parent / f"{d.name}.run.json").is_file()
    assert "role evidence" in capsys.readouterr().out
    res = json.loads((d / "points/give-poll-lp64-nortc/result.json").read_text())
    assert res["cbmc_exit"] == 10 and "exit" not in res and res["expected_failed"] == ["z_impl_k_sem_give.overflow.1"]
    assert sorted(p.name for p in (d / "twister").iterdir()) == ["command.txt", "run.log"]
    command = (d / "twister/command.txt").read_text()
    assert "-s kernel.unit.sem.cbmc.poll.lp64" in command and "--build-only" in command
    assert f"ZEPHYR_MODULES={world['repo']}" in command and "env -u ZEPHYR_BASE ZEPHYR_BASE=" in command
    raw = adapter.Raw(d)
    assert adapter.evidence_of(raw) == (True, [])
    assert sh("rev-parse", f"refs/cbmc/run/e/{d.name}", cwd=world["repo"]) == subj["revision"]


def test_the_run_records_the_review_facts_and_a_run_without_an_entry_is_not_evidence(world, capsys):
    assert go(world) == 0
    subj = json.loads((run_dir(world) / "subject.json").read_text())
    rv = subj["review"]
    assert rv["file"] == review.REVIEW_FILE and sorted(rv["blobs"]) == sorted(review.BOUND)
    assert rv["blobs"][review.BOUND[0]] == sh("rev-parse", f"HEAD:{review.BOUND[0]}", cwd=world["repo"])
    assert rv["entries"][0]["reviewer"] == "Jane Doe" and rv["entries"][0]["files"] == rv["blobs"]
    # a change of a bound file after the review: the next run is not evidence, and it names the file
    f = world["repo"] / "spec/tla/kernel/Waitable.tla"
    f.write_text("// changed\n")
    sh("add", "-A", cwd=world["repo"])
    sh("commit", "-q", "-m", "change", cwd=world["repo"])
    capsys.readouterr()
    assert go(world, out="out2") == 0
    out = capsys.readouterr().out
    assert "role historical" in out
    assert "differs from the newest review (Jane Doe, 2026-11-02) in spec/tla/kernel/Waitable.tla" in out
    # no entry
    (world["repo"] / review.REVIEW_FILE).write_text("entries: []\n")
    sh("add", "-A", cwd=world["repo"])
    sh("commit", "-q", "-m", "no entry", cwd=world["repo"])
    assert go(world, out="out3") == 0
    assert "the predicate is not reviewed at this version: no review" in capsys.readouterr().out


def test_the_helper_prints_the_blob_ids_and_names_the_file_that_differs(world, capsys):
    import argparse
    args = lambda **kw: argparse.Namespace(**{"rev": "HEAD", "check": False, **kw})       # noqa: E731
    assert review.cmd_review_hashes(args()) == 0
    out = capsys.readouterr().out
    assert out.startswith("    files:\n") and out.count("\n") == 1 + len(review.BOUND)
    assert f"      {review.BOUND[2]}: {sh('rev-parse', 'HEAD:' + review.BOUND[2], cwd=world['repo'])}" in out
    assert review.cmd_review_hashes(args(check=True)) == 0
    assert capsys.readouterr().out == "reviewed\n"
    (world["repo"] / review.BOUND[4]).write_text("// edited, not committed\n")
    a = argparse.Namespace(rev="worktree", check=True)
    assert review.cmd_review_hashes(a) == 1
    assert capsys.readouterr().out.strip().endswith("in " + review.BOUND[4])


def test_the_review_file_must_have_the_key_entries():
    assert review.parse("") == [] and review.parse("entries: []\n") == []
    assert review.parse("entries:\n  - {reviewer: a, date: 2026-11-02}\n")[0]["date"] == "2026-11-02"
    with pytest.raises(ValueError):
        review.parse("- reviewer: a\n")


def test_the_build_folder_is_removed_unless_asked(world, monkeypatch, tmp_path):
    made = []
    real = run.tempfile.mkdtemp
    monkeypatch.setattr(run.tempfile, "mkdtemp", lambda **kw: made.append(real(**kw)) or made[-1])
    go(world)
    assert not os.path.exists(made[0])
    go(world, "--keep-build", out="out2")
    assert os.path.exists(made[1])
    zephyr, ws, sdk, tc = open(os.path.join(made[1], "twister", "env.txt")).read().strip().split("|")
    assert zephyr == str(world["zephyr"]) and ws == str(world["tmp"] / "trees" / "ws-up")
    assert sdk == str(world["sdk"]) and tc == "zephyr"


def test_a_local_tree_is_not_evidence(world, capsys):
    other = world["tmp"] / "local-zephyr"
    other.mkdir()
    (other / "kernel").mkdir()
    (other / "kernel/sem.c").write_text("int other;\n")
    script(other / "scripts/twister", FAKE_TWISTER)
    sh("init", "-q", cwd=other)
    sh("add", "-A", cwd=other)
    sh("commit", "-q", "-m", "x", cwd=other)
    assert go(world, "--local-zephyr", str(other)) == 0
    d = run_dir(world)
    job = json.loads((d / "job.json").read_text())
    assert job["tree"]["local"] is True and job["tree"]["rev"] != job["tree"]["pin"]
    assert "role excluded: " in capsys.readouterr().out and not adapter.evidence_of(adapter.Raw(d))[0]


def test_a_dirty_tree_stops_the_run_before_it_starts(world):
    (world["zephyr"] / "stray").write_text("x")
    with pytest.raises(SystemExit, match="dirty"):
        go(world)
    assert not (world["tmp"] / "out").exists()


def test_a_tree_not_at_its_pin_stops_the_run(world):
    (world["zephyr"] / "kernel/sem.c").write_text("int changed;\n")
    sh("commit", "-q", "-am", "move", cwd=world["zephyr"])
    with pytest.raises(SystemExit, match="pinned rev"):
        go(world)


def test_a_dirty_safety_repo_stops_the_run(world):
    (world["repo"] / "stray").write_text("x")
    with pytest.raises(SystemExit, match="dirty, commit first"):
        go(world)


def test_the_tree_must_be_one_of_the_experiment(world):
    with pytest.raises(SystemExit, match="runs on the trees ws-up, not on other"):
        go(world, "--tree", "other")


def test_a_failed_build_leaves_the_failed_record_and_no_run_list_entry(world, monkeypatch):
    monkeypatch.setenv("FAKE_BUILD_STATUS", "3")
    with pytest.raises(SystemExit, match="the twister build failed"):
        go(world)
    d = run_dir(world)
    rec = json.loads((d.parent / f"{d.name}.failed.json").read_text())
    assert rec["step"] == "twister (build with the CBMC runs)" and rec["format"] == "cbmc-failed/1"
    assert not seal.seal_path(d).exists()


def test_only_needs_a_role_in_an_instance_and_makes_a_historical_run(world):
    from probatrix.cbmc import campaign
    out = world["tmp"] / "res" / "top"
    campaign.ensure_instances(Design(world["design"]), out, "")
    with pytest.raises(SystemExit, match="needs --role"):
        go(world, "--only", "give-poll-lp64-rtc", out=str(out))
    assert go(world, "--only", "give-poll-lp64-rtc", "--role", "historical",
              "--reason", "a part of the list", out=str(out)) == 0
    (entry,) = layout.load_instance(out)["runs"]
    assert entry["role"] == "historical" and entry["reason"] == "a part of the list" and entry["tree"] == "ws-up"
    d = run_dir(world, str(out), "ex-e")
    assert [p["id"] for p in adapter.Raw(d).points] == ["give-poll-lp64-rtc"]
    with pytest.raises(SystemExit, match="no such points: nope"):
        go(world, "--only", "nope")


def test_a_run_of_a_partial_list_without_a_role_is_historical_outside_an_instance(world, capsys):
    assert go(world, "--only", "give-poll-lp64-rtc") == 0
    out = capsys.readouterr().out
    assert "role historical: " in out and "1 points of the design that the run lacks" in out


def test_a_run_into_an_instance_is_in_its_run_list(world):
    from probatrix.cbmc import campaign
    out = world["tmp"] / "res" / "top"
    campaign.ensure_instances(Design(world["design"]), out, "")
    assert go(world, "--campaign", "c9", out=str(out)) == 0
    (entry,) = layout.load_instance(out)["runs"]
    assert entry["role"] == "evidence" and entry["campaign"] == "c9"
    assert entry["digest"] == seal.digest(run_dir(world, str(out), "ex-e"))


def test_the_role_follows_the_design_at_analysis_time(world):
    """A run that was evidence at import is historical after a subject file changed; a change outside the subject
    leaves it as it is; the role of the run list stays; a historical run stays in the listing with its reason."""
    from probatrix.cbmc import campaign
    from probatrix.core import build
    out = world["tmp"] / "res" / "top"
    campaign.ensure_instances(Design(world["design"]), out, "")
    assert go(world, out=str(out)) == 0
    repo = world["repo"]

    def roles():
        t, _ = build.build(out, design_root=world["design"])
        ej = json.loads((out / "ex-e" / "experiment.json").read_text())
        (r,) = layout.load_instance(out)["runs"]
        return t, ej, r

    t, ej, entry = roles()
    assert entry["role"] == "evidence" and ej["runs"][0]["role"] == "evidence"
    assert len(t.own_runs(out, "e")) == 1
    assert json.loads((out / "study.json").read_text())["hypotheses"][0]["verdict"] != "open"
    # a file outside the subject changes: the run is still evidence
    (repo / "other.txt").write_text("x\n")
    sh("add", "-A", cwd=repo)
    sh("commit", "-q", "-m", "other", cwd=repo)
    t, ej, entry = roles()
    assert ej["runs"][0]["role"] == "evidence" and len(t.own_runs(out, "e")) == 1
    # a subject file changes: historical now, evidence at import
    (repo / "tests/kernel/unit/sem/cbmc/configs.txt").write_text(CONFIGS + "\n# changed\n")
    sh("add", "-A", cwd=repo)
    sh("commit", "-q", "-m", "subject", cwd=repo)
    t, ej, entry = roles()
    (r,) = ej["runs"]
    assert (r["role"], r["role_at_import"]) == ("historical", "evidence")
    assert "the subject tree differs from the design at" in r["role_reason"]
    assert "tests/kernel/unit/sem/cbmc" in r["role_reason"]
    assert entry["role"] == "evidence" and "reason" not in entry          # the sealed run list is not rewritten
    assert t.own_runs(out, "e") == []
    sj = json.loads((out / "study.json").read_text())
    (h,) = sj["hypotheses"]                                  # no current evidence run: the checks wait, none is wrong
    assert h["verdict"] == "open" and {c["verdict"] for c in h["checks"]} == {"not evaluated"}
    assert sj["run_roles_changed"][0]["id"] == entry["id"] and sj["run_roles_changed"][0]["role"] == "historical"


def test_a_reach_run_reads_the_reach_results(world):
    world["experiment"]("reach", probes="tests/kernel/unit/sem/cbmc/reach.txt")
    assert go(world) == 0
    d = run_dir(world)
    raw = adapter.Raw(d)
    v = adapter.values_of(raw, raw.points[1], True)
    assert v["probes_reached"] == 2 == v["probes_expected"] and v["probes_missing"] == 0 and v["verdict"] == "fail"


def test_a_mutant_run(world):
    world["experiment"]("mutants", list="tests/kernel/unit/sem/cbmc/mutants.txt")
    assert go(world) == 0
    d = run_dir(world)
    assert sorted(p.name for p in (d / "points").iterdir()) == ["m_a", "m_b"]
    assert sorted(p.name for p in (d / "points/m_a").iterdir()) == ["result.json", "run.log", "sem.c"]
    raw = adapter.Raw(d)
    got = {p["id"]: adapter.values_of(raw, p, True) for p in raw.points}
    assert (got["m_a"]["verdict"], got["m_a"]["expected"], got["m_a"]["exit"]) == ("killed", "killed", 0)
    assert (got["m_b"]["verdict"], got["m_b"]["expected"]) == ("survived", "survived")


def test_a_mutant_tool_that_fails_stops_the_run(world, monkeypatch):
    world["experiment"]("mutants", list="tests/kernel/unit/sem/cbmc/mutants.txt")
    monkeypatch.setenv("FAKE_MUTANTS_STATUS", "2")
    with pytest.raises(SystemExit, match="mutants.py stopped with exit status 2"):
        go(world)


def test_the_repo_must_not_change_during_the_run(world, monkeypatch):
    real = run.run_steps

    def touch(*a, **kw):
        (world["repo"] / "late").write_text("x")
        return real(*a, **kw)

    monkeypatch.setattr(run, "run_steps", touch)
    with pytest.raises(SystemExit, match="changed during the run"):
        go(world)
    d = run_dir(world)
    assert (d.parent / f"{d.name}.failed.json").is_file()


def test_the_dry_run_makes_nothing(world, capsys):
    assert go(world, "--dry-run") == 0
    assert "give-poll-lp64-nortc" in capsys.readouterr().out and not (world["tmp"] / "out").exists()
