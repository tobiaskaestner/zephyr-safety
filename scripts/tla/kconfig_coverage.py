#!/usr/bin/env python3
# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""Report the Kconfig coverage of the TLA+ model configurations.

The script reads:

- the ``@kconfig`` tags of ``kernel/*.tla``, ``arch/arm/*.tla`` and
  ``lib/*.tla``, with the parser of the doc extension
  (``doc/_extensions/tla_extract.py``). A tag on a constant names
  the symbols that the constant models. A tag on a property (a definition
  with an ``@kind`` of PROPERTY_KINDS) names the symbols under which the
  property applies. A tag on another definition is a scope statement: it
  names the symbols that the definition assumes (for example an assumption
  of use). A scope statement needs no configuration that checks it.
- ``verification/mc/kconfig.yaml`` (scripts/tla/kconfig_map.py): for each symbol, its relevant values
  and the values of the library constants that give each one, or a reason why no configuration checks
  a value.
- the files ``mc.yaml`` below ``verification/mc/`` (scripts/tla/mc_runs.py): the model configurations
  that run (without the sensitivity runs). Only the models ``MC<Subject>`` count, not their variants
  (``MC<Subject><Variant>``: the example tests evaluate single states, the probes, the mutants and the
  generation check other things than the Kconfig values).
- ``verification/mc/<folder>/<Module>.tla`` and
  ``verification/mc/<folder>/configs/<Module>_<config>.cfg``: the value of each
  library constant in each configuration. The script finds the constant by
  its name in the ``INSTANCE ... WITH`` substitutions of the model (or in a
  definition or constant of the model with the same name), and reads the
  value from the ``CONSTANTS`` section of the configuration.

It reports each symbol and value with the configurations that check it,
and each guarded property with the configurations that check it. A gap is
a value without a configuration and without a reason, a symbol without
an entry in ``verification/mc/kconfig.yaml``, or a tagged property that no configuration
checks. A scope statement is listed, but it is never a gap.

Exit status: 0 without a gap, 1 with a gap, 2 on a setup error.

Usage: kconfig_coverage.py [-v]   (-v lists all configurations)
"""

import argparse
import re
import sys
from collections import defaultdict
from pathlib import Path

TOOLS = Path(__file__).resolve().parent              # scripts/tla: this script and the pins
SPEC = TOOLS.parent.parent / "spec" / "tla"
LIBRARY = ("lib", "arch/arm", "kernel")               # the folders of the modules of the spec
REPO = SPEC.parent.parent
sys.path.insert(0, str(REPO / "doc" / "_extensions"))

try:
    import tla_extract  # noqa: E402
except ImportError as err:  # pygments is missing
    sys.exit(f"kconfig_coverage: cannot import the doc extension parser: {err}\n"
             "Run the script with the Python of the doc build (it needs pygments).")

PROPERTY_KINDS = ("invariant", "action-property", "liveness", "probe")


def norm(text):
    """The text with one space between tokens, and no space inside brackets."""
    text = re.sub(r"\s+", " ", text.strip())
    return re.sub(r"\s*,\s*", ", ", text)


def library_tags():
    """The @kconfig tags of the modules in LIBRARY.

    Returns (constants, properties): constants maps a symbol to the set of
    constant names, properties maps a symbol to a list of (module, name).
    """
    constants = defaultdict(set)
    properties = defaultdict(list)
    for path in sorted(p for d in LIBRARY for p in (SPEC / d).glob("*.tla")):
        module = tla_extract.parse_file(path)
        for unit in module.units:
            symbols = [s for v in unit.tags.get("kconfig", []) for s in re.split(r"[\s,]+", v) if s]
            if not symbols:
                continue
            if unit.kind == "constants":
                for symbol in symbols:
                    constants[symbol].update(unit.names)
            elif unit.kind == "definition":
                kind = (unit.tags.get("kind") or ["definition"])[0]
                for symbol in symbols:
                    properties[symbol].append((module.name, unit.name, kind))
    return constants, properties


def value_map():
    """verification/mc/kconfig.yaml: symbol -> list of kconfig_map.Value."""
    sys.path.insert(0, str(TOOLS))
    import kconfig_map  # noqa: E402
    try:
        return kconfig_map.read()
    except kconfig_map.KconfigMapError as e:
        sys.exit(f"kconfig_coverage: {e}")


def runs():
    """The (module, config) pairs of the runs (the mc.yaml files, without the sensitivity runs) of the models
    MC<Subject>."""
    sys.path.insert(0, str(TOOLS))
    import mc_runs  # noqa: E402
    try:
        return [(r.module, r.config) for r in mc_runs.select(mc_runs.runs(SPEC / "verification" / "mc"))
                if mc_runs.variant(r.module) == ""]
    except mc_runs.RunError as e:
        sys.exit(f"kconfig_coverage: {e}")


def split_top(text):
    """Split text at the commas that are not inside brackets."""
    parts, depth, cur, i = [], 0, "", 0
    while i < len(text):
        two = text[i:i + 2]
        if two in ("<<", ">>"):
            depth += 1 if two == "<<" else -1
            cur += two
            i += 2
            continue
        ch = text[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
        i += 1
    parts.append(cur)
    return parts


_MODEL_CACHE = {}


def module_dir(module):
    """The folder of <module>.tla below verification/mc/ (module names are unique, the lists name the module only)."""
    found = sorted((SPEC / "verification" / "mc").glob(f"**/{module}.tla"))
    if len(found) != 1:
        sys.exit(f"kconfig_coverage: not one {module}.tla below verification/mc/ ({len(found)} found)")
    return found[0].parent


def model(module):
    """Substitutions, definitions and constants of verification/mc/<folder>/<module>.tla."""
    if module in _MODEL_CACHE:
        return _MODEL_CACHE[module]
    text = (module_dir(module) / f"{module}.tla").read_text()
    text = re.sub(r"\\\*[^\n]*", "", text)
    subst = {}
    for m in re.finditer(r"INSTANCE\s+\w+\s+WITH\s+(.*?)(?=\n\S|\Z)", text, re.S):
        for part in split_top(m.group(1)):
            if "<-" in part:
                name, expr = part.split("<-", 1)
                subst.setdefault(name.strip(), norm(expr))
    defs = {}
    for m in re.finditer(r"^(\w+)\s*==\s*(.*?)(?=\n\S|\Z)", text, re.M | re.S):
        defs[m.group(1)] = norm(m.group(2))
    consts = set()
    for m in re.finditer(r"^CONSTANTS?\s+(.*?)(?=\n\S|\Z)", text, re.M | re.S):
        consts.update(n.strip() for n in m.group(1).split(",") if n.strip())
    _MODEL_CACHE[module] = (subst, defs, consts)
    return _MODEL_CACHE[module]


def cfg(module, config):
    """The CONSTANTS assignments and the checked names of a configuration."""
    text = (module_dir(module) / "configs" / f"{module}_{config}.cfg").read_text()
    text = re.sub(r"\\\*[^\n]*", "", text)
    assign, checked, section = {}, set(), None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        head = stripped.split()[0]
        if head in ("CONSTANT", "CONSTANTS", "INVARIANT", "INVARIANTS", "PROPERTY", "PROPERTIES",
                    "SPECIFICATION", "INIT", "NEXT", "SYMMETRY", "VIEW", "CHECK_DEADLOCK", "ALIAS"):
            section = head.rstrip("S")
            rest = stripped[len(head):].strip()
            if section in ("INVARIANT", "PROPERTIE", "PROPERTY") and rest:
                checked.update(rest.split())
            continue
        if section == "CONSTANT":
            m = re.match(r"(\w+)\s*(=|<-)\s*(.*)", stripped)
            if m:
                assign[m.group(1)] = norm(m.group(3))
        elif section in ("INVARIANT", "PROPERTIE", "PROPERTY"):
            checked.update(stripped.split())
    return assign, checked


def constant_value(module, config, constant):
    """The value of the library constant in the configuration, or None."""
    subst, defs, consts = model(module)
    assign, _ = cfg(module, config)
    if constant in subst:
        expr = subst[constant]
    elif constant in defs:
        expr = defs[constant]
    elif constant in consts:
        expr = constant
    else:
        return None
    for _ in range(3):  # resolve a model constant or a short chain of definitions
        if expr in assign:
            expr = assign[expr]
        elif re.fullmatch(r"\w+", expr) and expr in defs:
            expr = defs[expr]
        else:
            break
    return expr


def matches(module, config, value):
    """The configuration gives each constant of a value of kconfig.yaml its TLA+ value."""
    return all(constant_value(module, config, c) == norm(tla) for c, tla in value.constants.items())


def shown(value):
    return ", ".join(f"{c} = {tla}" for c, tla in value.constants.items())


def checks_property(module, config, prop):
    """The configuration checks the library property prop (by an alias)."""
    _, defs, _ = model(module)
    _, checked = cfg(module, config)
    for name in checked:
        body = defs.get(name, "")
        if name == prop or re.fullmatch(rf"(\w+!)*{re.escape(prop)}", body):
            return True
    return False


def short(names, verbose):
    if verbose or len(names) <= 4:
        return ", ".join(names)
    return ", ".join(names[:4]) + f", ... ({len(names) - 4} more)"


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("-v", "--verbose", action="store_true", help="list all configurations")
    args = parser.parse_args()

    constants, properties = library_tags()
    values = value_map()
    model_runs = runs()
    gaps = 0

    print("Kconfig coverage of the model configurations")
    print(f"({len(model_runs)} model runs in the mc.yaml files of verification/mc/)\n")

    symbols = sorted(set(constants) | set(properties))
    for symbol in symbols:
        consts = sorted(constants.get(symbol, ()))
        print(f"{symbol}  (constants: {', '.join(consts) or '-'})")
        if symbol not in values:
            print("  GAP: no entry in verification/mc/kconfig.yaml")
            gaps += 1
        for v in values.get(symbol, []):
            if not v.checked:
                print(f"  {v.value:10} reason: {v.reason}")
                continue
            hits = [f"{m} {c}" for m, c in model_runs if matches(m, c, v)]
            if hits:
                print(f"  {v.value:10} {shown(v)}: {len(hits)} run{"s" if len(hits) != 1 else ""}: {short(hits, args.verbose)}")
            else:
                print(f"  {v.value:10} {shown(v)}: GAP, no configuration and no reason")
                gaps += 1
        for module, name, kind in properties.get(symbol, []):
            if kind not in PROPERTY_KINDS:
                print(f"  scope {module}!{name} ({kind}): a scope statement, no check necessary")
                continue
            hits = [f"{m} {c}" for m, c in model_runs if checks_property(m, c, name)]
            if not hits:
                print(f"  property {module}!{name} ({kind}): GAP, no configuration checks it")
                gaps += 1
                continue
            seen = defaultdict(list)
            for v in values.get(symbol, []):
                if not v.checked:
                    continue
                for hit in hits:
                    m, c = hit.split()
                    if matches(m, c, v):
                        seen[v.value].append(hit)
            detail = "; ".join(f"{v}: {len(h)}" for v, h in seen.items()) or "no mapped value"
            print(f"  property {module}!{name} ({kind}): {len(hits)} runs ({detail})")
        print()

    for symbol in sorted(set(values) - set(symbols)):
        print(f"{symbol}: WARNING, an entry in verification/mc/kconfig.yaml, but no @kconfig tag in kernel/, arch/arm/ "
              "or lib/\n")

    print(f"Result: {gaps} gap(s)")
    return 1 if gaps else 0


if __name__ == "__main__":
    sys.exit(main())
