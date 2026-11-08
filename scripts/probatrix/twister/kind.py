# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The kind "twister": twister runs of existing tests (the safety unit tests and the tests of the Zephyr tree).

One experiment is one list file (lists.py): each line is a point, one test scenario on one platform. The
expectation is simple: each test case passes. A run (run.py, adapter.py) is for one pinned tree: the experiment
names the trees that it can run on (key `trees`, as the cbmc experiments do), and each point of a run has that
tree. A repetition is one twister run of the list on that tree. The kind has no instance axis.
Importing this module registers the kind with probatrix.core.kinds and its schema folder with probatrix.core.schema.

The metric provider: a check reads one value of a repetition by name (metric: bad, status, cases, ...), without a
stat. The values are in VALUES. A value can be a number, a text or a boolean (core/checks.py: equals takes all
three, the numeric forms reject a text and a boolean).
"""

from pathlib import Path

from probatrix.core import config, kinds, schema
from probatrix.core.errors import NoValue

HERE = Path(__file__).resolve().parent
# The values that a check can read (metric names) and their types. adapter.py makes them from a raw run.
VALUES = {"status": str,            # the status of the suite: passed, failed, error, skipped, filtered, missing, ...
          "bad": int,               # the number of failed checks: test cases that are not passed (and not allowed)
          "bad_cases": str,         # their identifiers, sorted with commas, "-" for none
          "cases": int, "passed": int, "failed": int, "error": int, "skipped": int, "filtered": int, "other": int,
          "reason": str,            # the reason of twister for a suite or a case that is not passed, "-" for none
          "build_time": float, "execution_time": float,
          "zephyr_version": str, "toolchain": str,   # of twister.json (environment)
          "exit": int, "evidence": bool}


class TwisterKind(kinds.BaseKind):
    name = "twister"
    schema_prefix = "twister"
    schema_folder = HERE / "schemas"
    format_prefix = "twister"              # twister-run/1, twister-app-twister/1, twister-study/2, ...
    ref_prefix = "refs/twister"            # refs/twister/run/<experiment>/<UTC>
    dirt_paths = ("tests/kernel/unit",)    # the unit tests
    tool = "scripts/probatrix/study.py"

    # ---------------------------------------------------------------- points
    def lines(self, experiment):
        """The Test lines of the list file of an experiment (SystemExit with the error text, as points() must)."""
        from probatrix.twister import lists
        try:
            return lists.read_tests(config.project().repo / experiment["list"])
        except KeyError as e:
            raise SystemExit(f"error: the experiment {experiment.get('name')!r} has no key {e.args[0]}") from None
        except (OSError, lists.ListError) as e:
            raise SystemExit(f"error: {e}") from None

    def points(self, experiment):
        return [{"id": t.id, "axes": t.axes, "allow": list(t.allow)} for t in self.lines(experiment)]

    def generated_checks(self, experiment):
        """One check for each line: the number of test cases that are not passed is 0."""
        try:
            lines = self.lines(experiment)
        except SystemExit:
            return []
        return [{"id": f"{t.id}-passed", "metric": "bad", "select": {"point": t.id}, "expect": {"equals": 0}}
                for t in lines]

    # ---------------------------------------------------------------- adapters
    def run_json(self, run_dir, run_id, digest, made_by, experiment_file):
        from probatrix.twister import adapter
        return adapter.run_json(run_dir, run_id, digest, made_by, experiment_file)

    def app_json(self, run_dir, app, run_id, digest, made_by):
        from probatrix.twister import adapter
        return adapter.app_json(run_dir, app, run_id, digest, made_by)

    # ---------------------------------------------------------------- the provider
    def value(self, rep, metric, stat):
        if stat is not None:
            raise NoValue(f"{metric}: the kind twister has no stats (got {stat!r})")
        try:
            return rep["values"][metric]
        except KeyError:
            raise NoValue(f"the point has no value {metric!r}") from None

    def known(self, metric, stat):
        return stat is None and metric in VALUES

    def stat_needed(self, metric):
        return False

    # ---------------------------------------------------------------- roles
    def current_role(self, tree, folder, entry):
        """The role of a run at analysis time: its subject record against the design (subject.role_now)."""
        from probatrix.tlaplus import subject
        return subject.role_now(tree, folder, entry)

    # ---------------------------------------------------------------- commands
    def commands(self):
        """The CLI commands of the kind (campaign.py): twister."""
        from probatrix.twister import campaign
        return dict(campaign.COMMANDS)

    @property
    def cli_errors(self):
        from probatrix.twister import campaign
        return campaign.ERRORS

    # ---------------------------------------------------------------- lint
    def lint_experiment(self, e):
        """The generic lint (folder, experiment.md, points) and the rules between the keys: the list is inside a
        subject path, the paths exist, a test of the safety repo is inside a subject path, the trees have a manifest."""
        pts, out = super().lint_experiment(e)
        f, exp, repo = e.folder / "experiment.yaml", e.data, config.project().repo
        inside = lambda p: any(p == s or p.startswith(s.rstrip("/") + "/") for s in exp["subject"])   # noqa: E731
        if not inside(exp["list"]):
            out.append(("error", f, f"the list {exp['list']} is not inside a path of subject (a change of the "
                                    "file must change the subject tree)"))
        for key in ("subject", "tools"):
            for p in exp[key]:
                if not (repo / p).exists():
                    out.append(("error", f, f"{key}: {p} does not exist"))
        for pt in pts or []:
            ax = pt["axes"]
            if ax["root"] != "safety":
                continue
            if not (repo / ax["path"]).is_dir():
                out.append(("error", f, f"{pt['id']}: the test folder {ax['path']} is not in the safety repo"))
            elif not inside(ax["path"]):
                out.append(("error", f, f"{pt['id']}: the test folder {ax['path']} is not inside a path of subject"))
        from probatrix.benchmarks import kind as benchkind
        for t in exp["trees"]:
            if not (benchkind.KIND.trees_dir / f"{t}.yml").is_file():
                out.append(("error", f, f"trees: {t} has no tree file validation/trees/{t}.yml"))
        from probatrix.core import checks
        for a in e.acceptance:
            for p in checks.problems(a, self):
                out.append(("error", f, f"acceptance {a.get('id')}: {p}"))
        return pts, out


KIND = TwisterKind()
kinds.register(KIND)
schema.register(KIND.schema_prefix, KIND.schema_folder, default=False)   # latbench stays the default prefix
