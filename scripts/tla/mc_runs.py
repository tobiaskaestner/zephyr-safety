#!/usr/bin/env python3
# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The TLC runs of the models: the files mc.yaml.

Each folder with models below spec/tla/verification/mc/ has one mc.yaml, with the runs of the models of that
folder (scripts/tla/selftest/ has one for the selftest of TLC). The full list of runs is the set of all mc.yaml
files below the suite folder, in the order of their paths. The format is scripts/schemas/tla/mc-schema.yaml.

The checks of a file: the schema, no key twice, the model <module>.tla is in the folder of the file, the
configuration file exists (configs/<module>_<config>.cfg, or <module>_<config>.cfg in a folder without configs/),
each configuration of a model of the folder has a run, and the base of a sensitivity run is a run of the same
module in the same file. An id <module>:<config> is unique below the suite folder.

The selection (select()): a run with an opt-in tag (OPT_IN: sensitivity) is left out, unless the selection names
this tag (--tag) or the run (<module>:<config>). The other runs are in the selection, unless a tag of --exclude-tag
leaves them out, or --tag selects only the runs with one of its tags.

Usage:
  mc_runs.py lines <suite> [--folder F] [--tag T] [--exclude-tag T] [<module>[:<config>] ...]
        the selected runs in the line form that run_tlc.sh reads: <module> <config> <expected> [<key>=<value> ...]
  mc_runs.py check <suite>                          check all files (exit status 1 on an error)
  mc_runs.py folders <suite>                        the folders with a mc.yaml, relative to <suite>
  mc_runs.py models <suite>                         the modules with runs (all runs)
  mc_runs.py configs <suite> <module>               the configs of the runs of a module (all runs)
  mc_runs.py tags <suite>                           the tags of the runs

lines: --folder: a folder relative to <suite>; it selects the runs of the files in this folder and below it. --tag
(more than once): only the runs with at least one of these tags. --exclude-tag (more than once): not the runs with
one of these tags. <module> or <module>:<config>: only these runs; a <module>:<config> also selects a run with an
opt-in tag.
"""

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path

import yaml

FILE = "mc.yaml"
SCHEMA = Path(__file__).resolve().parent.parent / "schemas" / "tla" / "mc-schema.yaml"
FIELDS = ("states", "depth", "trace", "lasso", "heap", "repeat")   # the order of the keys in a line
# The opt-in tags: a run with one of them is not in a selection that does not name the tag or the run. sensitivity: a
# run that changes only bounds of its base run (spec/tla/verification/mc/README.rst, the sensitivity runs).
OPT_IN = ("sensitivity",)
# The variants of a model: a module MC<Subject><Variant> next to the model MC<Subject>
# (doc/specification/formal-design/design/conventions.rst, the names of the modules of verification/mc). Test: the
# example tests; Reach: the probes; Mutants: the model mutants; Gen: the model of the generated unit tests;
# Refinement: the refinement check.
VARIANTS = ("Test", "Reach", "Mutants", "Gen", "Refinement")


def variant(module):
    """The variant of a module of verification/mc: "" for a model MC<Subject>, the variant for MC<Subject><Variant>,
    None for a module without the prefix MC."""
    if not module.startswith("MC"):
        return None
    return next((v for v in VARIANTS if module.endswith(v) and len(module) > 2 + len(v)), "")


class RunError(ValueError):
    """A file with an error. The text starts with the path of the file."""


@dataclass(frozen=True)
class Run:
    module: str
    config: str
    expect: str
    violates: str = ""
    fields: dict = field(default_factory=dict)      # key of FIELDS -> value, in the order of FIELDS
    base: str = ""
    folder: str = ""                                # relative to the suite folder ("" for the suite folder)
    tags: tuple = ()

    @property
    def id(self):
        return f"{self.module}:{self.config}"

    @property
    def expected(self):
        """The expected result in the line form: pass, probes, no-states, or <expect>:<property> for expect
        detected, outside-aou and fail."""
        return f"{self.expect}:{self.violates}" if self.violates else self.expect

    def line(self):
        return " ".join([self.module, self.config, self.expected, *(f"{k}={v}" for k, v in self.fields.items())])


class StrictLoader(yaml.SafeLoader):
    """A safe loader that rejects a key that a mapping has twice."""


def _mapping(loader, node, deep=False):
    keys = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in keys:
            raise yaml.constructor.ConstructorError(None, None, f"the key {key!r} is given twice",
                                                    key_node.start_mark)
        keys.add(key)
    return loader.construct_mapping(node, deep)


StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)

_VALIDATOR = None


def _validator():
    global _VALIDATOR
    if _VALIDATOR is None:
        try:
            import jsonschema
        except ImportError:
            raise RunError(f"{SCHEMA}: the Python module jsonschema is missing (pip install jsonschema)") from None
        schema = yaml.safe_load(SCHEMA.read_text())
        _VALIDATOR = jsonschema.Draft202012Validator(schema)
    return _VALIDATOR


def read_file(path, suite):
    """The runs of one mc.yaml, in the order of the file. Raises RunError."""
    path, suite = Path(path), Path(suite)
    try:
        data = yaml.load(path.read_text(), Loader=StrictLoader)
    except (OSError, yaml.YAMLError) as e:
        raise RunError(f"{path}: {e}") from None
    errors = sorted(_validator().iter_errors(data), key=lambda e: list(e.path))
    if errors:
        e = errors[0]
        where = "/".join(str(p) for p in e.path) or "(top)"
        raise RunError(f"{path}: {where}: {e.message}")
    folder = path.parent
    configs = folder / "configs" if (folder / "configs").is_dir() else folder
    rel = folder.relative_to(suite).as_posix()
    rel = "" if rel == "." else rel
    out = []
    for key, entry in data["runs"].items():
        module, config = key.split(":")
        if not (folder / f"{module}.tla").is_file():
            raise RunError(f"{path}: {key}: no model {module}.tla in {folder}")
        cfg = configs / f"{module}_{config}.cfg"
        if not cfg.is_file():
            raise RunError(f"{path}: {key}: no configuration {cfg}")
        base = entry.get("base", "")
        if base and f"{module}:{base}" not in data["runs"]:
            raise RunError(f"{path}: {key}: the base {module}:{base} is not a run of this file")
        out.append(Run(module, config, entry["expect"], entry.get("violates", ""),
                       {k: entry[k] for k in FIELDS if k in entry}, base, rel,
                       tuple(entry.get("tags", ()))))
    # Each configuration of a model of this folder has a run, so the runs are all configurations.
    models = {p.stem for p in folder.glob("*.tla")}
    for cfg in sorted(configs.glob("*.cfg")):
        module, _, config = cfg.stem.partition("_")
        if module in models and f"{module}:{config}" not in data["runs"]:
            raise RunError(f"{path}: the configuration {cfg.name} has no run {module}:{config}")
    return out


def files(suite):
    """The mc.yaml files below the suite folder, in the order of their paths."""
    suite = Path(suite)
    return sorted(suite.rglob(FILE), key=lambda p: p.relative_to(suite).parts)


def runs(suite, folder=None):
    """All runs below the suite folder (select() selects from them). folder: a folder relative to the suite folder
    (its files and the files below it), or None (all). Raises RunError."""
    suite = Path(suite)
    paths = files(suite)
    if not paths:
        raise RunError(f"{suite}: no {FILE} below this folder")
    out, seen = [], {}
    for path in paths:
        for run in read_file(path, suite):
            if run.id in seen:
                raise RunError(f"{path}: {run.id} is also in {seen[run.id]}")
            seen[run.id] = path
            out.append(run)
    if folder:
        folder = Path(folder).as_posix().strip("/")
        known = {r.folder for r in out}
        if not any(f == folder or f.startswith(folder + "/") for f in known):
            raise RunError(f"{suite}: no {FILE} in or below the folder {folder}")
        out = [r for r in out if r.folder == folder or r.folder.startswith(folder + "/")]
    return out


def select(runs, tags=(), exclude_tags=(), names=()):
    """The selection of the runs. tags: only the runs with at least one of these tags (empty: all). exclude_tags:
    not the runs with one of these tags. A run with an opt-in tag (OPT_IN) is only in the selection if tags or
    names (ids <module>:<config>) name it."""
    out = []
    for r in runs:
        hidden = [t for t in r.tags if t in OPT_IN and t not in tags]
        if hidden and r.id not in names:
            continue
        if tags and not any(t in tags for t in r.tags):
            continue
        if any(t in exclude_tags for t in r.tags):
            continue
        out.append(r)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("lines", help="the runs in the line form of run_tlc.sh")
    p.add_argument("suite", type=Path)
    p.add_argument("--folder")
    p.add_argument("--tag", action="append", default=[])
    p.add_argument("--exclude-tag", action="append", default=[])
    p.add_argument("select", nargs="*", help="<module> or <module>:<config>")
    p = sub.add_parser("check", help="check all files")
    p.add_argument("suite", type=Path)
    p = sub.add_parser("folders", help="the folders with a mc.yaml")
    p.add_argument("suite", type=Path)
    p = sub.add_parser("models", help="the modules with runs")
    p.add_argument("suite", type=Path)
    p = sub.add_parser("tags", help="the tags of the runs")
    p.add_argument("suite", type=Path)
    p = sub.add_parser("configs", help="the configs of the runs of a module")
    p.add_argument("suite", type=Path)
    p.add_argument("module")
    args = ap.parse_args(argv)

    try:
        if args.cmd == "folders":
            for f in dict.fromkeys(r.folder for r in runs(args.suite, None)):
                print(f or ".")
            return 0
        selected = runs(args.suite, getattr(args, "folder", None))
        if args.cmd == "lines":
            selected = select(selected, args.tag, args.exclude_tag, [n for n in args.select if ":" in n])
    except RunError as e:
        print(f"mc_runs: {e}", file=sys.stderr)
        return 1 if args.cmd == "check" else 2
    if args.cmd == "check":
        print(f"{len(selected)} runs in {len(files(args.suite))} files")
    elif args.cmd == "lines":
        for r in selected:
            if not args.select or r.module in args.select or r.id in args.select:
                print(r.line())
    elif args.cmd == "models":
        for m in dict.fromkeys(r.module for r in selected):
            print(m)
    elif args.cmd == "tags":
        for tag in sorted({t for r in selected for t in r.tags}):
            print(tag)
    elif args.cmd == "configs":
        for r in selected:
            if r.module == args.module:
                print(r.config)
    return 0


if __name__ == "__main__":
    sys.exit(main())
