# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The kind "cbmc": CBMC checks of kernel code (the harness of tests/kernel/unit/sem/cbmc).

One experiment is one list file (lists.py): each line is a point. The mode of the experiment says what a point is:
step (CBMC on the harness in one configuration; the set of failed properties is the expected set), reach (the
same with the vacuity probes) or mutants (one code mutant of sem.c; the verdict is killed, survived or
not-applicable). A run (run.py, adapter.py) is for one pinned tree: the experiment names the trees that it can run on
(key `trees`, as the latency experiments do), and each point of a run has that tree. The kind has no instance axis.
Importing this module registers the kind with probatrix.core.kinds and its schema folder with probatrix.core.schema.

The metric provider: a check reads one value of a repetition by name (metric: verdict, failed, expected, ...), without
a stat. The values are in VALUES. A value can be a number, a text or a boolean (core/checks.py: equals takes all three,
the numeric forms reject a text and a boolean).
"""

from pathlib import Path

from probatrix.core import config, kinds, schema
from probatrix.core.errors import NoValue

HERE = Path(__file__).resolve().parent
MODES = ("step", "reach", "mutants")
# The values that a check can read (metric names) and their types. adapter.py makes them from a raw run.
VALUES = {"verdict": str,           # step, reach: pass (no property failed) or fail; mutants: killed, survived, not-applicable; error
          "failed": str,            # the failed properties (not the probes), sorted ids with commas, "-" for none
          "expected": str,          # the expected failed set (step, reach) or the expected verdict (mutants)
          "failures": int, "properties": int,
          "probes_reached": int, "probes_expected": int, "probes_missing": int, "probes_extra": int,
          "missing": str, "extra": str,
          "killed_in": int, "configs": int,
          "exit": int, "seconds": float, "evidence": bool}


class CbmcKind(kinds.BaseKind):
    name = "cbmc"
    schema_prefix = "cbmc"
    schema_folder = HERE / "schemas"
    format_prefix = "cbmc"                 # cbmc-run/1, cbmc-app-cbmc/1, cbmc-study/2, ...
    ref_prefix = "refs/cbmc"               # refs/cbmc/run/<experiment>/<UTC>
    dirt_paths = ("tests/kernel/unit",)    # the harness, its lists and the fakes
    tool = "scripts/probatrix/study.py"

    # ---------------------------------------------------------------- points
    def lines(self, experiment):
        """The lines of the list file of an experiment (SystemExit with the error text, as points() must):
        Config lines (step, reach) or Mutant lines (mutants)."""
        from probatrix.cbmc import lists
        repo = config.project().repo
        try:
            if experiment["mode"] == "mutants":
                return lists.read_mutants(repo / experiment["list"])
            configs = lists.read_configs(repo / experiment["list"])
            if experiment["mode"] == "reach":
                lists.check_probes(lists.read_probes(repo / experiment["probes"]), configs,
                                   str(repo / experiment["probes"]))
            return configs
        except KeyError as e:
            raise SystemExit(f"error: the experiment {experiment.get('name')!r} has no key {e.args[0]}") from None
        except (OSError, lists.ListError) as e:
            raise SystemExit(f"error: {e}") from None

    def probes(self, experiment):
        """{(fn, poll, model, rtc): [messages]} of a reach experiment, else {}."""
        from probatrix.cbmc import lists
        if experiment["mode"] != "reach":
            return {}
        return lists.read_probes(config.project().repo / experiment["probes"]).by_config

    def points(self, experiment):
        lines = self.lines(experiment)
        if experiment["mode"] == "mutants":
            return [{"id": m.id, "axes": {"fn": m.fn}, "fn": m.fn, "expected": m.expected, "commit": m.commit}
                    for m in lines]
        probes = self.probes(experiment)
        return [{"id": c.id, "axes": c.axes, "expected": c.expected, "failed": list(c.failed),
                 **({"probes": list(probes[c.key])} if probes else {})} for c in lines]

    def generated_checks(self, experiment):
        """One or more checks for each line. Step: the verdict is pass if no property is expected to fail,
        else fail, and the failed set is the expected set. Reach: the same for the properties, and the probes of
        the configuration are all reached and no other probe is. Mutants: the verdict is the expected one."""
        try:
            lines = self.lines(experiment)
            probes = self.probes(experiment)
        except SystemExit:
            return []
        out = []
        for ln in lines:
            sel = {"point": ln.id}

            def add(suffix, metric, value):
                out.append({"id": f"{ln.id}-{suffix}", "metric": metric, "select": sel, "expect": {"equals": value}})

            if experiment["mode"] == "mutants":
                add("verdict", "verdict", ln.expected)
                continue
            add("verdict", "verdict", "fail" if ln.failed else "pass")
            add("failed", "failed", ln.expected)
            if probes:
                add("probes-reached", "probes_reached", len(probes[ln.key]))
                add("probes-missing", "probes_missing", 0)
                add("probes-extra", "probes_extra", 0)
        return out

    # ---------------------------------------------------------------- adapters
    def run_json(self, run_dir, run_id, digest, made_by, experiment_file):
        from probatrix.cbmc import adapter
        return adapter.run_json(run_dir, run_id, digest, made_by, experiment_file)

    def app_json(self, run_dir, app, run_id, digest, made_by):
        from probatrix.cbmc import adapter
        return adapter.app_json(run_dir, app, run_id, digest, made_by)

    # ---------------------------------------------------------------- the provider
    def value(self, rep, metric, stat):
        if stat is not None:
            raise NoValue(f"{metric}: the kind cbmc has no stats (got {stat!r})")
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
        from probatrix.core import subject
        return subject.role_now(tree, folder, entry)

    # ---------------------------------------------------------------- commands
    def commands(self):
        """The CLI commands of the kind (campaign.py): cbmc."""
        from probatrix.cbmc import campaign
        return dict(campaign.COMMANDS)

    @property
    def cli_errors(self):
        from probatrix.cbmc import campaign
        return campaign.ERRORS

    # ---------------------------------------------------------------- lint
    def lint_experiment(self, e):
        """The generic lint (folder, experiment.md, points) and the rules between the keys: probes go with the mode
        reach, the lists are inside a subject path, the paths exist, the trees have a manifest."""
        pts, out = super().lint_experiment(e)
        f, exp, repo = e.folder / "experiment.yaml", e.data, config.project().repo
        inside = lambda p: any(p == s or p.startswith(s.rstrip("/") + "/") for s in exp["subject"])   # noqa: E731
        if exp["mode"] == "reach" and "probes" not in exp:
            out.append(("error", f, "the mode reach needs probes: the list file of the probes"))
        if exp["mode"] != "reach" and "probes" in exp:
            out.append(("error", f, "probes is for the mode reach only"))
        for key in ("list", "probes"):
            if key in exp and not inside(exp[key]):
                out.append(("error", f, f"the {key} {exp[key]} is not inside a path of subject (a change of the "
                                        "file must change the subject tree)"))
        for key in ("subject", "tools"):
            for p in exp[key]:
                if not (repo / p).exists():
                    out.append(("error", f, f"{key}: {p} does not exist"))
        from probatrix.benchmarks import kind as benchkind
        for t in exp["trees"]:
            if not (benchkind.KIND.trees_dir / f"{t}.yml").is_file():
                out.append(("error", f, f"trees: {t} has no tree file validation/trees/{t}.yml"))
        from probatrix.core import checks
        for a in e.acceptance:
            for p in checks.problems(a, self):
                out.append(("error", f, f"acceptance {a.get('id')}: {p}"))
        return pts, out


KIND = CbmcKind()
kinds.register(KIND)
schema.register(KIND.schema_prefix, KIND.schema_folder, default=False)   # latbench stays the default prefix
