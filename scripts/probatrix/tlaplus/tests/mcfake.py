# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""A fake folder of mc.yaml files for the tests of the kind tlaplus.

write_mc(repo, text) makes spec/tla/verification/mc/<folder>/ in a test repository: one mc.yaml with the runs of
the text (the line form <module> <config> <expected> [<key>=<value> ...] that mc_runs.py gives), a model file for
each module and a configuration file for each run. It also copies the reader (scripts/tla/mc_runs.py) and its schema
from the real repository, because lists.read_runs() uses the reader of the repository of the folder.
"""

import shutil

from probatrix.core import config

REAL = config.project().repo
MC = "spec/tla/verification/mc"
READER = ("scripts/tla/mc_runs.py", "scripts/schemas/tla/mc-schema.yaml")


def copy_reader(repo):
    for rel in READER:
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REAL / rel, repo / rel)


def to_yaml(text):
    """The mc.yaml text of the runs of a text in the line form. A key base= or tags=<a>,<b> goes to the run."""
    out = ["runs:"]
    for raw in text.splitlines():
        words = raw.split()
        if not words or words[0].startswith("#"):
            continue
        module, cfg, expected, *fields = words
        out.append(f"  {module}:{cfg}:")
        if expected.startswith("fail:"):
            out += ["    expect: fail", f"    violates: {expected[5:]}"]
        else:
            out.append(f"    expect: {expected}")
        for kv in fields:
            key, _, value = kv.partition("=")
            if key == "tags":                       # tags=a,b -> a list
                value = "[" + ", ".join(value.split(",")) + "]"
            out.append(f"    {key}: {value}")
    return "\n".join(out) + "\n"


def write_mc(repo, text, folder="kernel/sem", reader=True):
    """Write the runs of the text as <repo>/spec/tla/verification/mc/<folder>/mc.yaml (see the module text)."""
    if reader:
        copy_reader(repo)
    d = repo / MC / folder
    (d / "configs").mkdir(parents=True, exist_ok=True)
    for old in (d / "configs").glob("*.cfg"):         # each configuration has a run (mc_runs.py checks it)
        old.unlink()
    for raw in text.splitlines():
        words = raw.split()
        if len(words) < 2 or words[0].startswith("#"):
            continue
        (d / f"{words[0]}.tla").write_text(f"---- MODULE {words[0]} ----\n====\n")
        (d / "configs" / f"{words[0]}_{words[1]}.cfg").write_text("")
    (d / "mc.yaml").write_text(to_yaml(text))
    return d
