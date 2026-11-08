# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The campaign side of the kind tlaplus: the plan, the hooks (the TLC lock), the pre-flight check, the commands."""

import hashlib
import json
import stat
import sys
from pathlib import Path

import pytest
import yaml

from probatrix.benchmarks import trees
from probatrix.core import campaign as engine
from probatrix.core import cli, config, layout
from probatrix.core.campaign import PLANNED, SKIPPED, CampaignError
from probatrix.core.design import Design
from probatrix.tlaplus import campaign, tools
from probatrix.tlaplus import kind as kindmod
from probatrix.tlaplus.tests.mcfake import write_mc

K = kindmod.KIND
JAR = b"jar"
PIN = hashlib.sha256(JAR).hexdigest()


def write_experiment(folder, name, tool="tlc"):
    folder.mkdir(parents=True)
    method = {"traces": "trace", "apalache": "apalache"}.get(tool, "mc")
    (folder / "experiment.yaml").write_text(yaml.safe_dump({
        "name": name, "tool": tool, "subject": [f"spec/tla/verification/{method}"],
        "list": "spec/tla/verification/mc" if tool == "tlc" else f"spec/tla/verification/{method}/expected.txt",
        "tools": ["scripts/tla"]}))
    (folder / "experiment.md").write_text("x")


@pytest.fixture
def world(tmp_path):
    """A design: top (a, d with the tool apalache), sub-study s (b, c with the tool traces) and a study r that runs a again."""
    repo = tmp_path / "repo"
    write_mc(repo, "A default pass\n", folder="a")
    (repo / "spec/tla/verification/apalache").mkdir(parents=True)
    (repo / "spec/tla/verification/apalache/expected.txt").write_text("A default pass\n")
    (repo / "spec/tla/verification/trace").mkdir()
    (repo / "spec/tla/verification/trace/expected.txt").write_text("default test_a accept\n")
    (repo / "scripts/tla").mkdir(parents=True, exist_ok=True)
    (repo / "scripts/tla/tla2tools.sha256").write_text(f"{PIN}  tla2tools.jar\n")
    design = repo / "design"
    (design / "st-s").mkdir(parents=True)
    (design / "st-r").mkdir(parents=True)
    (design / "study.yaml").write_text(yaml.safe_dump({"name": "top", "kind": "tlaplus", "experiments": ["a", "d"],
                                                       "substudies": ["s", "r"]}))
    (design / "st-s" / "study.yaml").write_text(yaml.safe_dump({"name": "s", "experiments": ["b", "c"]}))
    (design / "st-r" / "study.yaml").write_text(yaml.safe_dump({"name": "r", "imports": [
        {"study": "", "experiment": "a", "mode": "rerun"}]}))
    write_experiment(design / "ex-a", "a")
    write_experiment(design / "ex-d", "d", "apalache")
    write_experiment(design / "st-s" / "ex-b", "b")
    write_experiment(design / "st-s" / "ex-c", "c", "traces")
    project = config.Project.at(repo, design_root=design, roots=(config.Root(design, "tlaplus"),))
    with config.use(project):
        yield {"repo": repo, "design": design, "root": Design(design), "tmp": tmp_path}


def states(items):
    return [(i["experiment"], i["study"], i["state"]) for i in items]


def test_the_plan_runs_the_tools_that_have_a_run_tool(world):
    got = campaign.plan(world["design"], design=world["root"])
    assert states(got) == [("a", "", PLANNED), ("d", "", SKIPPED), ("b", "s", PLANNED), ("c", "s", PLANNED),
                           ("a", "r", PLANNED)]
    assert "no run tool" in got[1]["note"] and got[0]["design"] == "design/ex-a/experiment.yaml"
    assert "tree" not in got[0]


def test_the_plan_of_a_study_an_experiment_only_and_skip(world):
    assert states(campaign.plan(world["design"] / "st-s", design=world["root"])) == [("b", "s", PLANNED), ("c", "s", PLANNED)]
    assert states(campaign.plan(world["design"] / "st-s" / "ex-c", design=world["root"])) == [("c", "s", PLANNED)]
    got = campaign.plan(world["design"], only=["a", "b"], skip=["a"], design=world["root"])
    assert states(got) == [("a", "", SKIPPED), ("b", "s", PLANNED), ("a", "r", SKIPPED)]


def test_a_plan_without_a_planned_experiment_is_an_error(world):
    with pytest.raises(CampaignError, match="no experiments to run"):
        campaign.plan(world["design"], only=["d"], design=world["root"])


def test_the_command_of_the_run_tool(world, tmp_path):
    rec = type("Rec", (), {"id": "20261101T000000Z", "data": {"role": "evidence"}})()
    item = {"design": "design/ex-a/experiment.yaml"}
    cmd = campaign.TlaplusHooks().run_command(rec, item, tmp_path / "inst", False)
    assert cmd[:2] == [sys.executable, campaign.run_py()]
    assert str(campaign.run_py()).endswith("scripts/probatrix/tlaplus/run.py")
    assert cmd[2] == config.project().repo / "design/ex-a/experiment.yaml"
    assert cmd[3:] == ["--out", tmp_path / "inst", "--campaign", "20261101T000000Z", "--role", "evidence"]
    rec.data = {"role": "excluded", "reason": "test"}
    cmd = campaign.TlaplusHooks().run_command(rec, item, tmp_path / "inst", True)
    assert cmd[-5:] == ["--role", "excluded", "--reason", "test", "--warn-as-error"]


def test_the_instance_folders_are_those_of_the_formal_design(world, tmp_path):
    lab = type("Lab", (), {"results": tmp_path / "results"})()
    folder = campaign.TlaplusHooks().ensure_instance(lab, world["root"], {"study": "s"}, print)
    assert folder == lab.results / "top" / "st-s"
    assert layout.load_instance(lab.results / "top")["format"] == "tlaplus-instance/1"


class FakeLab:
    def __init__(self, tmp_path, archive=True, java=True):
        self.folder = tmp_path / "lab"
        self.results = self.folder / "results"
        self.locks = self.folder / ".lab" / "locks"
        self.config_file = self.folder / ".lab" / "config"
        self.results.mkdir(parents=True, exist_ok=True)
        self.tlaplus_archive = tmp_path / "archive" if archive else None
        self.tlaplus_java_home = tmp_path / "jdk" if java else None


def tool_files(tmp_path, jar=JAR, java=True):
    jar_path = tools.jar_path(tmp_path / "archive", PIN)
    jar_path.parent.mkdir(parents=True)
    jar_path.write_bytes(jar)
    if java:
        j = tmp_path / "jdk" / "bin" / "java"
        j.parent.mkdir(parents=True)
        j.write_text("#!/bin/sh\necho 'openjdk version \"25\"' >&2\necho rt >&2\n")
        j.chmod(j.stat().st_mode | stat.S_IXUSR)


def check(world, tmp_path, monkeypatch, lab=None, items=None, locked=False):
    lab = lab or FakeLab(tmp_path)
    monkeypatch.setattr(trees, "repo_state", lambda path: ("a" * 40, ""))
    items = items or campaign.plan(world["design"], design=world["root"])
    return {w: (s, t) for s, w, t in campaign.preflight(lab, items, world["root"], log=lambda m: None, locked=locked)}


def test_the_preflight_check_passes(world, tmp_path, monkeypatch):
    tool_files(tmp_path)
    got = check(world, tmp_path, monkeypatch)
    assert got["design repo"][0] == "ok" and got["jar pin"] == ("ok", PIN[:12]) and got["jar"][0] == "ok"
    assert got["java"] == ("ok", 'openjdk version "25"') and got["disk"][0] == "ok"
    assert got["tlc lock"] == ("ok", "free"), got["lint"]
    assert got["lint"][0] in ("ok", "warn"), got["lint"]
    assert not any(s == "fail" for s, _ in got.values())


def test_the_preflight_check_names_a_missing_key(world, tmp_path, monkeypatch):
    got = check(world, tmp_path, monkeypatch, lab=FakeLab(tmp_path, java=False))
    s, text = got["tlaplus tools"]
    assert s == "fail" and "no [tlaplus] java_home" in text and "add the line 'java_home = <path>'" in text
    got = check(world, tmp_path, monkeypatch, lab=FakeLab(tmp_path, archive=False))
    assert "no [tlaplus] archive" in got["tlaplus tools"][1]


def test_the_preflight_check_names_a_missing_jar_a_wrong_jar_and_a_missing_java(world, tmp_path, monkeypatch):
    tool_files(tmp_path, jar=b"other", java=False)
    got = check(world, tmp_path, monkeypatch)
    assert got["jar"][0] == "fail" and "has the hash" in got["jar"][1] and "the pin is" in got["jar"][1]
    assert got["java"][0] == "fail"
    tools.jar_path(tmp_path / "archive", PIN).unlink()
    assert "no archived jar with the hash" in check(world, tmp_path, monkeypatch)["jar"][1]


def test_the_preflight_check_fails_if_another_campaign_holds_the_lock(world, tmp_path, monkeypatch):
    tool_files(tmp_path)
    lab = FakeLab(tmp_path)
    engine.take_lock(lab, "other", [campaign.LOCK_KEY], campaign.RESOURCE)
    try:
        assert check(world, tmp_path, monkeypatch, lab=lab)["tlc lock"] == ("fail", "held by the campaign other")
        assert "tlc lock" not in check(world, tmp_path, monkeypatch, lab=lab, locked=True)
    finally:
        engine.drop_lock(lab, "other")


def test_the_hooks_take_the_tlc_lock():
    hooks = campaign.TlaplusHooks()
    assert hooks.kind is K and hooks.resource_keys({"experiments": []}) == ["host"]
    assert hooks.resource.label == "tlc"
    lab = type("Lab", (), {"locks": Path("/nonexistent")})()
    assert hooks.resource.lock_file(lab, "host") == lab.locks / "tlc-host.lock"


def test_two_tlc_campaigns_cannot_hold_the_lock_at_the_same_time(tmp_path):
    lab = FakeLab(tmp_path)
    engine.take_lock(lab, "one", ["host"], campaign.RESOURCE)
    try:
        with pytest.raises(CampaignError, match="the campaign one runs on host"):
            engine.take_lock(lab, "two", ["host"], campaign.RESOURCE)
    finally:
        engine.drop_lock(lab, "one")
    engine.take_lock(lab, "two", ["host"], campaign.RESOURCE)
    engine.drop_lock(lab, "two")


def test_the_run_of_a_campaign_is_found_by_the_shared_function(world, tmp_path):
    class Lab:
        results = tmp_path / "results"

    folder = campaign.TlaplusHooks().ensure_instance(Lab, world["root"], {"study": "s"}, print)
    data = layout.load_instance(folder)
    data["runs"] = [{"id": "b/20261101T120000Z", "digest": "sha256:x", "role": "evidence", "campaign": "c1"}]
    (folder / "instance.json").write_text(json.dumps(data))
    e = {"experiment": "b", "instance": "top/st-s", "started": "2026-11-01T11:00:00+00:00"}
    assert campaign.TlaplusHooks().run_of_campaign(Lab, e, "c1") == "b/20261101T120000Z"


def test_the_kind_gives_the_commands_import_lab_and_tlaplus():
    assert sorted(K.commands()) == ["import-lab", "tlaplus"]
    assert campaign.ERRORS and all(e in K.cli_errors for e in campaign.ERRORS)
    p = cli.parser()
    args = p.parse_args(["tlaplus", "campaign", "run", "validation/formal/kernel-spec", "--only", "mc-expected",
                         "--skip", "x"])
    assert (args.only, args.skip, args.role, args.func) == (["mc-expected"], ["x"], "evidence", campaign.cmd_run)
    args = p.parse_args(["tlaplus", "campaign", "check", "f", "--warn-as-error"])
    assert args.func is campaign.cmd_check and args.warn_as_error is True
    args = p.parse_args(["tlaplus", "campaign", "resume", "20261101T000000Z"])
    assert args.func is campaign.cmd_resume and args.id == "20261101T000000Z"


def test_the_command_names_of_the_kinds_do_not_clash():
    assert cli.commands()["tlaplus"][0] is K and cli.commands()["import-lab"][0] is K
    assert cli.commands()["campaign"][0] is not K
    assert {name for name, cmd in cli.commands().items() if cmd[0] is K} == {"tlaplus", "import-lab"}


def test_the_real_design_plans_both_experiments_of_the_formal_root():
    root = config.project().repo / "validation" / "formal" / "kernel-spec"
    got = campaign.plan(root)
    assert [(i["experiment"], i["study"]) for i in got] == [
        ("mc-expected", "design-properties"), ("mc-expected", "reproducibility"), ("trace-ksem", "code-conformance")]
    assert all(i["state"] == PLANNED for i in got)
