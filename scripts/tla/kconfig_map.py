#!/usr/bin/env python3
# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The Kconfig values of the model configurations: the file spec/tla/verification/mc/kconfig.yaml.

For each Kconfig symbol of a @kconfig tag of the TLA+ library, the file gives its relevant values. A value gives the
TLA+ values of the library constants that check it, or the reason why no configuration checks it (not-checked). The
format is scripts/schemas/tla/kconfig-schema.yaml. The checks: the schema, no key twice, each key of a mapping is a
text (a number as a label of a value needs quotes), and each module of modules is a module of the library.

The readers: kconfig_coverage.py (the Kconfig coverage of the model runs) and check_traces.py (the model constants
of a recorded trace, from the Kconfig values of its build).

Usage:
  kconfig_map.py check       check the file (exit status 1 on an error)
  kconfig_map.py values      one line for each value: <symbol> <value> <constant>=<TLA+ value> ... or - <reason>
"""

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path

import yaml

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))

import mc_runs  # noqa: E402

SPEC = TOOLS.parent.parent / "spec" / "tla"
FILE = SPEC / "verification" / "mc" / "kconfig.yaml"
SCHEMA = TOOLS.parent / "schemas" / "tla" / "kconfig-schema.yaml"
LIBRARY = ("lib", "arch/arm", "kernel")               # the folders of the modules of the library
NOT_CHECKED = "not-checked"


class KconfigMapError(ValueError):
    """The file has an error. The text starts with the path of the file."""


@dataclass(frozen=True)
class Value:
    symbol: str
    value: str                                      # the label: y, n, a number or a short name
    constants: dict = field(default_factory=dict)   # library constant -> TLA+ value (as text); empty if not checked
    reason: str = ""                                # the reason of not-checked

    @property
    def checked(self):
        return bool(self.constants)


def _keys_are_texts(node, where):
    if isinstance(node, dict):
        for key, sub in node.items():
            if not isinstance(key, str):
                raise KconfigMapError(f"{where}: the key {key!r} is not a text (give it in quotes)")
            _keys_are_texts(sub, f"{where}/{key}")


def read(path=None, library=None):
    """symbol -> [Value], in the order of the file. library: the folder of the library (default: spec/tla).
    Raises KconfigMapError."""
    path = Path(path or FILE)
    try:
        data = yaml.load(path.read_text(), Loader=mc_runs.StrictLoader)
    except (OSError, yaml.YAMLError) as e:
        raise KconfigMapError(f"{path}: {e}") from None
    _keys_are_texts(data, str(path))
    try:
        import jsonschema
    except ImportError:
        raise KconfigMapError(f"{SCHEMA}: the Python module jsonschema is missing (pip install jsonschema)") from None
    validator = jsonschema.Draft202012Validator(yaml.safe_load(SCHEMA.read_text()))
    e = jsonschema.exceptions.best_match(validator.iter_errors(data))     # the most specific error
    if e is not None:
        raise KconfigMapError(f"{path}: {'/'.join(str(p) for p in e.absolute_path) or '(top)'}: {e.message}")
    library = Path(library or SPEC)
    known = {p.stem for d in LIBRARY for p in (library / d).glob("*.tla")}
    out = {}
    for symbol, entry in data["symbols"].items():
        for module in entry.get("modules", ()):
            if module not in known:
                raise KconfigMapError(f"{path}: symbols/{symbol}/modules: {module} is not a module of the library "
                                      f"({', '.join(LIBRARY)})")
        out[symbol] = [Value(symbol, label, {} if NOT_CHECKED in v else dict(v), v.get(NOT_CHECKED, ""))
                       for label, v in entry["values"].items()]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=("check", "values"))
    ap.add_argument("--file", type=Path, help="another file (default: verification/mc/kconfig.yaml)")
    args = ap.parse_args(argv)
    try:
        symbols = read(args.file)
    except KconfigMapError as e:
        print(f"kconfig_map: {e}", file=sys.stderr)
        return 1
    if args.cmd == "check":
        print(f"{len(symbols)} symbols, {sum(len(v) for v in symbols.values())} values")
    else:
        for values in symbols.values():
            for v in values:
                rest = " ".join(f"{c}={t}" for c, t in v.constants.items()) if v.checked else f"- {v.reason}"
                print(f"{v.symbol} {v.value} {rest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
