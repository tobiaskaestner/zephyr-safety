#!/usr/bin/env python3
# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""Write the Kconfig values that a TLA+ object depends on, from the .config of a build.

    kconfig_snapshot.py --object KSem --dotconfig <build>/zephyr/.config --out kconfig.json

The symbols are the symbols of the @kconfig tags (the parser of the doc extension, as in kconfig_coverage.py) of
the module of the object and of each module that it extends or instances, directly or through another module
(kernel/*.tla, arch/arm/*.tla and lib/*.tla). The output is one JSON object:

    {"object": "KSem", "modules": ["KSem", "Scheduler", ...], "symbols": {"CONFIG_POLL": "y", ...}}

A value is "y", "n" (the .config has "# CONFIG_X is not set"), a number as text, a string without quotes, or null (the
.config does not know the symbol: the architecture or the board has no such option). The trace check
(check_traces.py) reads the file with verification/mc/kconfig.yaml and takes the values of the model constants from it.
"""

import argparse
import json
import re
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent              # scripts/tla: this script and the pins
SPEC = TOOLS.parent.parent / "spec" / "tla"
REPO = SPEC.parent.parent
sys.path.insert(0, str(REPO / "doc" / "_extensions"))

try:
    import tla_extract  # noqa: E402
except ImportError as err:  # pygments is missing
    sys.exit(f"kconfig_snapshot: cannot import the doc extension parser: {err}")

COMMENT = re.compile(r"\\\*.*$", re.M)
BLOCK = re.compile(r"\(\*.*?\*\)", re.S)


def module_path(name, spec=SPEC):
    for folder in ("kernel", "arch/arm", "lib"):
        p = Path(spec) / folder / f"{name}.tla"
        if p.is_file():
            return p
    return None


def used_modules(name, spec=SPEC):
    """The module and the modules that it extends or instances, directly or not (the modules of the library only)."""
    seen, todo = [], [name]
    while todo:
        n = todo.pop(0)
        path = module_path(n, spec)
        if n in seen or path is None:
            continue
        seen.append(n)
        text = BLOCK.sub("", COMMENT.sub("", path.read_text()))
        for m in re.finditer(r"\bEXTENDS\s+([\w,\s]+?)\s*\n", text):
            todo += [x for x in re.split(r"[\s,]+", m.group(1)) if x]
        todo += re.findall(r"\bINSTANCE\s+(\w+)", text)
    return seen


def symbols_of(modules, spec=SPEC):
    """The sorted symbols of the @kconfig tags of the modules."""
    out = set()
    for n in modules:
        for unit in tla_extract.parse_file(module_path(n, spec)).units:
            for v in unit.tags.get("kconfig", []):
                out.update(s for s in re.split(r"[\s,]+", v) if s)
    return sorted(out)


def read_dotconfig(path):
    """{symbol: value} of a .config: y, n, a number or a string without quotes. A symbol that it does not name is absent."""
    values = {}
    for line in Path(path).read_text().splitlines():
        m = re.match(r"^# (CONFIG_\w+) is not set$", line)
        if m:
            values[m.group(1)] = "n"
            continue
        m = re.match(r"^(CONFIG_\w+)=(.*)$", line)
        if m:
            v = m.group(2)
            values[m.group(1)] = v[1:-1] if len(v) >= 2 and v[0] == v[-1] == '"' else v
    return values


def snapshot(obj, dotconfig, spec=SPEC):
    modules = used_modules(obj, spec)
    if not modules:
        raise ValueError(f"no module {obj} in {spec}")
    config = read_dotconfig(dotconfig)
    return {"object": obj, "modules": modules, "symbols": {s: config.get(s) for s in symbols_of(modules, spec)}}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--object", required=True)
    p.add_argument("--dotconfig", required=True)
    p.add_argument("--out", required=True)
    a = p.parse_args(argv)
    try:
        data = snapshot(a.object, a.dotconfig)
    except ValueError as e:
        print(f"kconfig_snapshot: {e}", file=sys.stderr)
        return 2
    Path(a.out).write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
