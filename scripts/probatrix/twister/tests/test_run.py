# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The run tool run.py, with a fake twister, and a small git repo as the safety repo and as the Zephyr tree. The real
twister runs in the lab (the campaigns of the work stream), not here."""

import json
import os
import stat
import subprocess
import sys

import pytest
import yaml

from probatrix.benchmarks import trees as trees_mod
from probatrix.core import config, layout, seal
from probatrix.core.design import Design
from probatrix.twister import adapter, lists, run
from probatrix.twister import kind as kindmod

K = kindmod.KIND
LIST = """safety t/unit s1 unit_testing allow=skipped
safety t/unit s2 unit_testing
zephyr tests/kernel/semaphore/semaphore kernel.semaphore native_sim
"""
# Writes a twister.json for each -s and -p, junk in the build folders, and prints what it saw.
FAKE_TWISTER = """#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
vals = lambda flag: [a[i + 1] for i, x in enumerate(a) if x == flag]
out = vals("-O")[0]
print("env", os.environ.get("ZEPHYR_BASE"), os.environ.get("ZEPHYR_MODULES", "-"), os.environ.get("ZEPHYR_SDK_INSTALL_DIR"))
print("cwd", os.getcwd())
print("args", " ".join(a))
if os.environ.get("FAKE_NO_JSON"):
    sys.exit(2)
fail = os.environ.get("FAKE_FAIL", "").split(",")
suites = []
for s in vals("-s"):
    for p in vals("-p"):
        d = f"{out}/{p}/host_gnu/{s}"
        os.makedirs(d, exist_ok=True)
        open(f"{d}/testbinary", "w").write("binary")
        open(f"{d}/build.log", "w").write("built")
        st = "failed" if s in fail else "passed"
        cases = [{"identifier": f"{s}.a", "status": "passed"}, {"identifier": f"{s}.b", "status": st}]
        suites.append({"name": s, "platform": p + "/" + p, "path": vals("-T")[0],
                       "status": st, "testcases": cases, "execution_time": "0.1", "build_time": "1.5"})
open(f"{out}/twister.json", "w").write(json.dumps({"environment": {"zephyr_version": "vfake", "toolchain": "fake"},
                                                    "testsuites": suites}))
open(f"{out}/twister.log", "w").write("log")
open(f"{out}/twister.xml", "w").write("<xml/>")
sys.exit(1 if any(s in fail for s in vals("-s")) else 0)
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
    monkeypatch.delenv("FAKE_FAIL", raising=False)
    monkeypatch.delenv("FAKE_NO_JSON", raising=False)
    repo = tmp_path / "repo"
    (repo / "t/unit").mkdir(parents=True)
    (repo / "t/unit/testcase.yaml").write_text("tests: {}\n")
    (repo / "t/tests.txt").write_text(LIST)
    (repo / "scripts/probatrix/twister").mkdir(parents=True)
    (repo / "scripts/probatrix/twister/run.py").write_text("# tool\n")
    design = repo / "design"
    (design / "ex-e").mkdir(parents=True)
    (design / "study.yaml").write_text(yaml.safe_dump({"name": "top", "kind": "twister", "question": "q",
                                                       "experiments": ["e"]}))

    def experiment(**kw):
        d = {"name": "e", "list": "t/tests.txt", "trees": ["ws-up"], "subject": ["t"],
             "tools": ["scripts/probatrix/twister/run.py"], **kw}
        (design / "ex-e" / "experiment.yaml").write_text(yaml.safe_dump(d))
        (design / "ex-e" / "experiment.md").write_text("x")
        sh("add", "-A", cwd=repo)
        sh("commit", "-q", "-m", "x", cwd=repo)

    sh("init", "-q", cwd=repo)
    experiment()
    zephyr = tmp_path / "trees" / "ws-up" / "zephyr"
    script(zephyr / "scripts/twister", FAKE_TWISTER)
    (zephyr / "tests/kernel/semaphore/semaphore").mkdir(parents=True)
    sh("init", "-q", cwd=zephyr)
    sh("add", "-A", cwd=zephyr)
    sh("commit", "-q", "-m", "zephyr", cwd=zephyr)
    pin = sh("rev-parse", "HEAD", cwd=zephyr)
    sdk = tmp_path / "sdk"
    sdk.mkdir()
    (sdk / "sdk_version").write_text("1.0.1\n")
    bin_ = tmp_path / "bin"
    for t in ("cmake", "ninja", "gcc"):
        script(bin_ / t, f"#!/bin/sh\necho '{t} fake 1.0'\n")
    monkeypatch.setenv("PATH", f"{bin_}{os.pathsep}{os.environ['PATH']}")
    cfg = {"trees": {"ws-up": {"repos": {"zephyr": {"rev": pin, "path": "zephyr"}}}}, "root": tmp_path / "trees",
           "toolchain": {"zephyr_sdk": {"version": "1.0.1", "path": str(sdk)}}, "lab": None}
    monkeypatch.setattr(trees_mod, "load", lambda root=None, **kw: cfg)
    monkeypatch.chdir(tmp_path)                           # no lab space
    project = config.Project.at(repo, design_root=design, roots=(config.Root(design, "twister"),))
    with config.use(project):
        yield {"repo": repo, "zephyr": zephyr, "pin": pin, "sdk": sdk, "tmp": tmp_path, "experiment": experiment,
               "design": design, "cfg": cfg}


def go(world, *extra, out="out"):
    exp = world["design"] / "ex-e" / "experiment.yaml"
    return run.main([str(exp), "--out", str(world["tmp"] / out), *extra])


def run_dir(world, out="out", exp="e"):
    (d,) = [p for p in (world["tmp"] / out / exp).iterdir() if p.is_dir()]
    return d


def files(d):
    return sorted(str(p.relative_to(d)) for p in d.rglob("*") if p.is_file())


# ------------------------------------------------------------ small parts
def test_the_environment_of_twister(monkeypatch, tmp_path):
    monkeypatch.setenv("ZEPHYR_BASE", "/other")
    monkeypatch.setenv("ZEPHYR_MODULES", "/other")
    env = run.tool_env(tmp_path / "z", tmp_path / "sdk")
    assert env["ZEPHYR_BASE"] == str(tmp_path / "z") and "ZEPHYR_MODULES" not in env
    assert env["ZEPHYR_SDK_INSTALL_DIR"] == str(tmp_path / "sdk") and env["ZEPHYR_TOOLCHAIN_VARIANT"] == "zephyr"
    assert env["PATH"].split(os.pathsep)[0] == os.path.dirname(sys.executable)


def test_the_twister_command_of_each_root(tmp_path):
    tests = lists.parse_tests("safety t/a s1 unit_testing\nsafety t/a s2 unit_testing\nsafety t/b s3 native_sim\n")
    cmd = run.twister_command("safety", tests, "/z", "/repo", "/out")
    assert cmd[1:] == ["/z/scripts/twister", "-T", "/repo/t/a", "-T", "/repo/t/b", "-s", "s1", "-s", "s2", "-s", "s3",
                       "-p", "unit_testing", "-p", "native_sim", "-O", "/out", "-x=ZEPHYR_MODULES=/repo"]
    assert "--inline-logs" not in cmd
    cmd = run.twister_command("zephyr", lists.parse_tests("zephyr tests/k s native_sim\n"), "/z", "/repo", "/out")
    assert cmd[1:] == ["/z/scripts/twister", "-T", "/z/tests/k", "-s", "s", "-p", "native_sim", "-O", "/out"]


def test_the_command_text_has_the_folder_and_the_variables(tmp_path):
    env = {"ZEPHYR_BASE": "/z", "ZEPHYR_TOOLCHAIN_VARIANT": "zephyr", "ZEPHYR_SDK_INSTALL_DIR": "/my sdk"}
    text = run.command_text(["python", "/z/scripts/twister", "-p", "x"], "/ws", env)
    assert text.startswith("cd /ws && env -u ZEPHYR_BASE ZEPHYR_BASE=/z ZEPHYR_TOOLCHAIN_VARIANT=zephyr ")
    assert "ZEPHYR_SDK_INSTALL_DIR='/my sdk' python /z/scripts/twister -p x" in text


def test_prune_keeps_the_logs_and_the_json_and_removes_the_rest(tmp_path):
    for f in ("twister.json", "twister.log", "twister.xml", "p/x/build.log", "p/x/handler.log", "p/x/testbinary",
              "p/x/zephyr/zephyr.elf", "q/y/CMakeCache.txt"):
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_text("x")
    run.prune(tmp_path)
    assert files(tmp_path) == ["p/x/build.log", "p/x/handler.log", "twister.json", "twister.log"]
    assert not (tmp_path / "q").exists() and not (tmp_path / "p/x/zephyr").exists()


def test_the_tool_version_of_a_missing_tool_is_none():
    assert run.tool_version(["no-such-tool-xyz", "--version"]) is None


def test_the_run_list_entry(world):
    out = world["tmp"] / "res" / "top"
    from probatrix.twister import campaign
    folder = campaign.ensure_instances(Design(world["design"]), out, "")
    rd = folder / "ex-e" / "20261101T000000Z"
    rd.mkdir(parents=True)
    (rd / "f").write_text("x")
    digest = seal.write(rd)
    assert run.add_run(folder, rd, role="evidence", campaign="c1", tree="ws-up") == "e/20261101T000000Z"
    entry = layout.load_instance(folder)["runs"][0]
    assert entry == {"id": "e/20261101T000000Z", "digest": digest, "role": "evidence", "campaign": "c1", "tree": "ws-up"}


# ------------------------------------------------------------ a run
def test_a_run_on_the_pinned_tree_is_an_evidence_run(world, capsys):
    assert go(world) == 0
    d = run_dir(world)
    assert sorted(p.name for p in d.iterdir()) == ["job.json", "subject.json", "tools.json", "twister"]
    assert sorted(p.name for p in (d / "twister").iterdir()) == ["safety", "zephyr"]
    assert files(d / "twister/safety") == ["command.txt", "out/twister.json", "out/twister.log",
                                           "out/unit_testing/host_gnu/s1/build.log",
                                           "out/unit_testing/host_gnu/s2/build.log", "run.log"]          # no testbinary, no twister.xml
    assert files(d / "twister/zephyr") == ["command.txt", "out/native_sim/host_gnu/kernel.semaphore/build.log",
                                          "out/twister.json", "out/twister.log", "run.log"]
    job = json.loads((d / "job.json").read_text())
    assert job["status"] == "complete" and job["tree"]["rev"] == job["tree"]["pin"] == world["pin"]
    assert job["tree"]["local"] is False and job["repo"]["dirty"] is False and job["only"] is False
    assert [(g["root"], g["exit"]) for g in job["groups"]] == [("safety", 0), ("zephyr", 0)]
    assert [p["id"] for p in job["points"]] == ["s1@unit_testing", "s2@unit_testing", "kernel.semaphore@native_sim"]
    assert job["points"][0]["allow"] == ["skipped"]
    tools = json.loads((d / "tools.json").read_text())
    assert tools["sdk"]["version"] == "1.0.1" and tools["gcc"] == "gcc fake 1.0" and tools["host"]["arch"]
    subj = json.loads((d / "subject.json").read_text())
    assert subj["zephyr"] == {"commit": world["pin"]} and "jar_pin" not in subj
    assert subj["revision"] == sh("rev-parse", "HEAD", cwd=world["repo"])
    assert seal.verify(d).startswith("sha256:")
    assert (d.parent / f"{d.name}.run.json").is_file()
    assert "role evidence" in capsys.readouterr().out
    raw = adapter.Raw(d)
    assert adapter.evidence_of(raw) == (True, [])
    assert sh("rev-parse", f"refs/twister/run/e/{d.name}", cwd=world["repo"]) == subj["revision"]
    v = adapter.values_of(raw, raw.points[0], True)
    assert (v["status"], v["bad"], v["zephyr_version"]) == ("passed", 0, "vfake")


def test_twister_gets_its_environment_its_folder_and_the_modules_of_the_safety_repo(world):
    go(world)
    d = run_dir(world)
    log = (d / "twister/safety/run.log").read_text().splitlines()
    assert log[0] == f"env {world['zephyr']} - {world['sdk']}"              # the modules go by -x, not by the environment
    assert log[1] == f"cwd {world['tmp'] / 'trees' / 'ws-up'}"
    assert f"-x=ZEPHYR_MODULES={world['repo']}" in log[2] and f"-T {world['repo']}/t/unit" in log[2]
    zlog = (d / "twister/zephyr/run.log").read_text().splitlines()
    assert zlog[0] == f"env {world['zephyr']} - {world['sdk']}"                 # no module for the tests of the tree
    cmd = (d / "twister/safety/command.txt").read_text()
    assert cmd.startswith(f"cd {world['tmp'] / 'trees' / 'ws-up'} && env -u ZEPHYR_BASE ZEPHYR_BASE=")
    assert "-O " + str(d / "twister/safety/out") in cmd


def test_a_failed_test_is_a_result_and_the_run_is_complete(world, monkeypatch, capsys):
    monkeypatch.setenv("FAKE_FAIL", "s2")
    assert go(world) == 0
    d = run_dir(world)
    job = json.loads((d / "job.json").read_text())
    assert job["status"] == "complete" and [(g["root"], g["exit"]) for g in job["groups"]] == [("safety", 1), ("zephyr", 0)]
    raw = adapter.Raw(d)
    v = {p["id"]: adapter.values_of(raw, p, True) for p in raw.points}
    assert v["s2@unit_testing"]["bad"] == 1 and v["s2@unit_testing"]["bad_cases"] == "s2.b"
    assert v["s1@unit_testing"]["bad"] == 0 and v["kernel.semaphore@native_sim"]["bad"] == 0
    assert adapter.evidence_of(raw)[0] is True and "role evidence" in capsys.readouterr().out


def test_a_twister_that_wrote_no_json_leaves_missing_points(world, monkeypatch, capsys):
    monkeypatch.setenv("FAKE_NO_JSON", "1")
    assert go(world) == 0
    assert "wrote no twister.json" in capsys.readouterr().out
    d = run_dir(world)
    raw = adapter.Raw(d)
    v = adapter.values_of(raw, raw.points[0], True)
    assert (v["status"], v["bad"], v["exit"], v["reason"]) == ("missing", 1, 2, "no twister.json")


def test_only_runs_some_points_and_needs_a_role_in_an_instance(world, capsys):
    assert go(world, "--only", "kernel.semaphore@native_sim", "--role", "excluded", "--reason", "try") == 0
    d = run_dir(world)
    assert sorted(p.name for p in (d / "twister").iterdir()) == ["zephyr"]
    assert [p["id"] for p in json.loads((d / "job.json").read_text())["points"]] == ["kernel.semaphore@native_sim"]
    assert json.loads((d / "job.json").read_text())["only"] is True
    with pytest.raises(SystemExit, match="no such points: nope"):
        go(world, "--only", "nope", out="o2")


def test_a_dry_run_lists_the_commands_and_runs_nothing(world, capsys):
    assert go(world, "--dry-run") == 0
    text = capsys.readouterr().out
    assert "2 twister runs" in text and "  s2@unit_testing" in text and "-O '<out>'" in text
    assert not (world["tmp"] / "out").exists()


def test_a_dirty_repo_stops_the_run(world):
    (world["repo"] / "t/new.txt").write_text("x")
    with pytest.raises(SystemExit, match="not clean|dirty"):
        go(world)
    assert not (world["tmp"] / "out").exists()


def test_a_tree_that_is_not_at_its_pin_stops_the_run(world, monkeypatch):
    def broken(cfg, tree, repos=None):
        raise trees_mod.TreeError("tree is dirty")
    monkeypatch.setattr(trees_mod, "check_tree", broken)
    with pytest.raises(SystemExit, match="tree is dirty"):
        go(world)


def test_a_tree_that_the_experiment_does_not_name_stops_the_run(world):
    with pytest.raises(SystemExit, match="runs on the trees ws-up, not on other"):
        go(world, "--tree", "other")


def test_a_missing_host_tool_stops_the_run(world, monkeypatch):
    monkeypatch.setattr(run.shutil, "which", lambda t: None if t == "ninja" else f"/bin/{t}")
    with pytest.raises(SystemExit, match="ninja is not installed"):
        go(world)


def test_a_local_tree_is_not_evidence(world, capsys):
    assert go(world, "--local-zephyr", str(world["zephyr"])) == 0
    out = capsys.readouterr().out
    assert "role excluded" in out and "local tree" in out
    assert json.loads((run_dir(world) / "job.json").read_text())["tree"]["local"] is True


def test_a_run_into_an_instance_is_added_to_its_run_list(world):
    from probatrix.twister import campaign
    folder = campaign.ensure_instances(Design(world["design"]), world["tmp"] / "res" / "top", "")
    assert go(world, out=str(folder)) == 0
    data = layout.load_instance(folder)
    assert data["format"] == "twister-instance/1"
    (entry,) = data["runs"]
    assert entry["role"] == "evidence" and entry["tree"] == "ws-up" and entry["id"].startswith("e/")


def test_the_tree_must_not_change_during_the_run(world, monkeypatch):
    zephyr = world["zephyr"]
    orig = run.run_group

    def dirty(*a, **kw):
        r = orig(*a, **kw)
        (zephyr / "stray.txt").write_text("x")
        return r
    monkeypatch.setattr(run, "run_group", dirty)
    with pytest.raises(SystemExit, match="changed during the run"):
        go(world)
    assert any(p.name.endswith(".failed.json") for p in (world["tmp"] / "out" / "e").iterdir())
