# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The campaign side of the kind twister: the plan, the instance folders, the hooks, the commands."""

import json
import sys

import pytest
import yaml

from probatrix.twister import campaign
from probatrix.twister import kind as kindmod
from probatrix.core import campaign as engine
from probatrix.core import cli, config, layout
from probatrix.core.campaign import PLANNED, SKIPPED, CampaignError
from probatrix.core.design import Design

K = kindmod.KIND


def write_experiment(folder, name, trees):
    folder.mkdir(parents=True)
    (folder / "experiment.yaml").write_text(yaml.safe_dump({
        "name": name, "list": "t/tests.txt", "subject": ["t"], "tools": ["t"], "trees": trees}))
    (folder / "experiment.md").write_text("x")


@pytest.fixture
def world(tmp_path):
    """A design: top (a), sub-study s (b, c); a runs on ws-up, b on ws-up and ws-safety, c on ws-safety."""
    repo = tmp_path / "repo"
    (repo / "t").mkdir(parents=True)
    (repo / "t/tests.txt").write_text("zephyr a s p\n")
    design = repo / "design"
    (design / "st-s").mkdir(parents=True)
    (design / "study.yaml").write_text(yaml.safe_dump({"name": "top", "kind": "twister", "experiments": ["a"],
                                                       "substudies": ["s"]}))
    (design / "st-s" / "study.yaml").write_text(yaml.safe_dump({"name": "s", "experiments": ["b", "c"]}))
    write_experiment(design / "ex-a", "a", ["ws-up"])
    write_experiment(design / "st-s" / "ex-b", "b", ["ws-up", "ws-safety-770fdef"])
    write_experiment(design / "st-s" / "ex-c", "c", ["ws-safety-770fdef"])
    project = config.Project.at(repo, design_root=design, roots=(config.Root(design, "twister"),))
    with config.use(project):
        yield {"repo": repo, "design": design, "root": Design(design)}


def states(items):
    return [(i["experiment"], i["study"], i["state"], i["tree"]) for i in items]


def test_the_plan_of_the_top_study(world):
    items = campaign.plan(world["design"], "ws-up", design=world["root"])
    assert states(items) == [("a", "", PLANNED, "ws-up"), ("b", "s", PLANNED, "ws-up"), ("c", "s", SKIPPED, "ws-up")]
    assert items[1]["design"] == "design/st-s/ex-b/experiment.yaml"
    assert items[2]["note"] == "the experiment runs on ws-safety-770fdef, not on ws-up"


def test_the_plan_of_a_study_and_an_experiment(world):
    items = campaign.plan(world["design"] / "st-s", "ws-safety-770fdef", design=world["root"])
    assert states(items) == [("b", "s", PLANNED, "ws-safety-770fdef"), ("c", "s", PLANNED, "ws-safety-770fdef")]
    items = campaign.plan(world["design"] / "st-s" / "ex-c", "ws-safety-770fdef", design=world["root"])
    assert [i["experiment"] for i in items] == ["c"]


def test_only_and_skip(world):
    items = campaign.plan(world["design"], "ws-up", only=["b"], design=world["root"])
    assert [i["experiment"] for i in items] == ["b"]
    items = campaign.plan(world["design"], "ws-up", skip=["a"], design=world["root"])
    assert states(items)[0] == ("a", "", SKIPPED, "ws-up") and items[0]["note"] == "--skip"


def test_a_plan_without_a_planned_experiment_is_an_error(world):
    with pytest.raises(CampaignError, match="no experiments to run"):
        campaign.plan(world["design"] / "st-s" / "ex-c", "ws-up", design=world["root"])
    with pytest.raises(CampaignError, match="no experiments to run"):
        campaign.plan(world["design"], "ws-up", only=["c"], design=world["root"])


def test_a_folder_outside_the_design_is_an_error(world, tmp_path):
    with pytest.raises(CampaignError, match="not a study or experiment folder of the design"):
        campaign.plan(tmp_path, "ws-up", design=world["root"])
    with pytest.raises(CampaignError, match="is not an experiment of the study"):
        campaign.plan(world["design"] / "ex-nope", "ws-up", design=world["root"])


def test_the_instance_folders(world, tmp_path):
    results = tmp_path / "results" / "top"
    f = campaign.ensure_instances(world["root"], results, "s")
    assert f == results / "st-s"
    top = layout.load_instance(results)
    assert top["format"] == "twister-instance/1" and top["instance"] == "top" and top["runs"] == []
    assert top["design"]["folder"] == "design" and top["substudies"] == ["top/s"]
    assert layout.load_instance(f)["instance"] == "top/s"
    assert campaign.ensure_instances(world["root"], results, "s") == f             # again: nothing changes
    assert campaign.ensure_instances(world["root"], results, "") == results


def test_the_command_of_the_run_tool(world, tmp_path):
    lab = type("Lab", (), {"folder": tmp_path})()
    rec = type("Rec", (), {"id": "20261101T000000Z", "data": {"role": "evidence"}, "lab": lab})()
    item = {"design": "design/ex-a/experiment.yaml", "tree": "ws-up"}
    cmd = campaign.TwisterHooks().run_command(rec, item, tmp_path / "inst", False)
    assert cmd[:2] == [sys.executable, campaign.run_py()]
    assert cmd[2] == config.project().repo / "design/ex-a/experiment.yaml"
    assert cmd[3:] == ["--out", tmp_path / "inst", "--tree", "ws-up", "--campaign", "20261101T000000Z", "--role",
                       "evidence"]
    rec.data = {"role": "excluded", "reason": "test"}
    cmd = campaign.TwisterHooks().run_command(rec, item, tmp_path / "inst", True)
    assert cmd[-5:] == ["--role", "excluded", "--reason", "test", "--warn-as-error"]


def test_the_hooks_take_no_lock():
    hooks = campaign.TwisterHooks()
    assert hooks.resource is None and hooks.kind is K and hooks.resource_keys({"experiments": []}) == []
    assert engine.take_lock(None, "id", ["any"], hooks.resource) is None           # a kind without a resource: no lock


def test_the_run_of_a_campaign(world, tmp_path):
    class Lab:
        results = tmp_path / "results"

    folder = campaign.ensure_instances(world["root"], Lab.results / "top", "s")
    data = layout.load_instance(folder)
    data["runs"] = [{"id": "b/20261101T120000Z", "digest": "sha256:x", "role": "evidence", "campaign": "c1"},
                    {"id": "b/20261101T100000Z", "digest": "sha256:y", "role": "evidence", "campaign": "c1"}]
    campaign.save(folder, data)
    e = {"experiment": "b", "instance": "top/st-s", "started": "2026-11-01T11:00:00+00:00"}
    assert campaign.run_of_campaign(Lab, e, "c1") == "b/20261101T120000Z"          # after the start of the experiment
    assert campaign.run_of_campaign(Lab, e, "c2") is None
    assert campaign.run_of_campaign(Lab, {"experiment": "b"}, "c1") is None
    assert json.loads((folder / "instance.json").read_text())["runs"][0]["campaign"] == "c1"


def test_the_post_command_builds_and_writes_the_pages(tmp_path):
    post = campaign.Post(type("R", (), {})(), tmp_path / "results" / "top")
    cmd = post.command()
    assert " && " in cmd and "analysis build" in cmd and "analysis html" in cmd and str(tmp_path / "results" / "top") in cmd


def test_the_kind_gives_the_command_twister():
    assert list(K.commands()) == ["twister"]
    assert campaign.ERRORS and K.cli_errors == campaign.ERRORS
    p = cli.parser()
    args = p.parse_args(["twister", "campaign", "run", "validation/testing/kernel-tests", "--tree", "ws-up",
                         "--only", "sem-unit", "--skip", "sem-zephyr"])
    assert (args.tree, args.only, args.skip, args.role, args.func) == ("ws-up", ["sem-unit"], ["sem-zephyr"], "evidence",
                                                                       campaign.cmd_run)
    args = p.parse_args(["twister", "campaign", "check", "f", "--tree", "ws-up", "--warn-as-error"])
    assert args.func is campaign.cmd_check and args.warn_as_error is True
    args = p.parse_args(["twister", "campaign", "resume", "20261101T000000Z"])
    assert args.func is campaign.cmd_resume and args.id == "20261101T000000Z"
    with pytest.raises(SystemExit):
        p.parse_args(["twister", "campaign", "run", "f"])                               # --tree is required


def test_the_command_names_of_the_kinds_do_not_clash():
    assert "twister" in cli.commands() and cli.commands()["twister"][0] is K
    assert "campaign" in cli.commands() and cli.commands()["campaign"][0] is not K


# ------------------------------------------------------------ the pre-flight check
def check(world, tmp_path, monkeypatch, which=lambda t: f"/usr/bin/{t}", tree_error=None, sdk_error=None, items=None):
    from probatrix.benchmarks import trees
    lab = type("Lab", (), {"results": tmp_path / "results", "folder": tmp_path})()
    (tmp_path / "results").mkdir(exist_ok=True)
    cfg = {"trees": {"ws-up": {}}, "toolchain": {}}
    monkeypatch.setattr(trees, "load", lambda **kw: cfg)
    monkeypatch.setattr(trees, "repo_state", lambda path: ("a" * 40, ""))

    def toolchain(c):
        if sdk_error:
            raise trees.TreeError(sdk_error)
        return tmp_path / "sdk"

    def check_tree(c, t, repos=None):
        if tree_error:
            raise trees.TreeError(tree_error)

    monkeypatch.setattr(trees, "check_toolchain", toolchain)
    monkeypatch.setattr(trees, "check_tree", check_tree)
    monkeypatch.setattr(campaign.shutil, "which", which)
    items = items or campaign.plan(world["design"], "ws-up", design=world["root"])
    return {w: (s, t) for s, w, t in campaign.preflight(lab, items, world["root"], log=lambda m: None)}


def test_the_preflight_check_passes(world, tmp_path, monkeypatch):
    got = check(world, tmp_path, monkeypatch)
    assert got["design repo"][0] == "ok" and got["cmake"] == ("ok", "/usr/bin/cmake") and got["ninja"][0] == "ok"
    assert got["gcc"][0] == "ok"
    assert got["zephyr sdk"][0] == "ok" and got["tree ws-up"][0] == "ok" and got["disk"][0] == "ok"
    assert got["lint"][0] in ("ok", "warn") and not any(s == "fail" for s, _ in got.values())


def test_the_preflight_check_names_each_problem(world, tmp_path, monkeypatch):
    got = check(world, tmp_path, monkeypatch, which=lambda t: None if t == "ninja" else "/bin/x",
                tree_error="ws-up/zephyr: /x is at abc, pinned rev is def", sdk_error="Zephyr SDK not found at /y")
    assert got["ninja"] == ("fail", "is not installed") and got["cmake"][0] == "ok"
    assert got["tree ws-up"] == ("fail", "ws-up/zephyr: /x is at abc, pinned rev is def")
    assert got["zephyr sdk"] == ("fail", "Zephyr SDK not found at /y")


def test_the_preflight_check_looks_only_at_the_trees_of_the_plan(world, tmp_path, monkeypatch):
    items = campaign.plan(world["design"], "ws-safety-770fdef", design=world["root"])
    got = check(world, tmp_path, monkeypatch, items=items)
    assert "tree ws-safety-770fdef" in got and "tree ws-up" not in got
