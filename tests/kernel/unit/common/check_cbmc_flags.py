#!/usr/bin/env python3
# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0
"""Check that the goto-cc compiles of the CBMC harness get the flags of testbinary.

    check_cbmc_flags.py --compile-commands compile_commands.json --reference <source>
                        --args-dir <dir> --ok <file> --harness-macros <macro>...

kernel_unit_cbmc() (cmake/modules/kernel_unit.cmake) compiles the harness through the launcher
cbmc_goto_cc.sh, which writes the arguments of each goto-cc run to <args-dir>/<tag>.args
(one argument in each line). This tool compares them with the compile command of the
reference source of testbinary in compile_commands.json. Both lists lose first what
belongs to the compile of one file (the compiler, -o, -c, the source, the dependency
options -MD -MT -MF and their values) and the harness definitions (-D<macro>=...). The
rest must be equal, in the same order. A harness-only definition may be missing in the
reference, not the other way. On success the tool writes the file --ok.
"""

import argparse
import json
import shlex
import sys
from pathlib import Path

WITH_VALUE = {"-o", "-MT", "-MF", "-MQ", "-I", "-D", "-isystem", "-include", "-imacros", "-T"}
DROP_WITH_VALUE = {"-o", "-MT", "-MF", "-MQ"}
DROP = {"-c", "-MD", "-MMD", "-MP"}


def flags(args, source, macros):
    """The flags of one compile without what belongs to one file and the harness macros."""
    out, i = [], 0
    while i < len(args):
        a = args[i]
        if a in DROP_WITH_VALUE:
            i += 2
            continue
        if a in DROP or a == source or a.endswith(("/ksem_harness.c",)) and not a.startswith("-"):
            i += 1
            continue
        if a.startswith("-D") and a[2:].split("=", 1)[0] in macros:
            i += 1
            continue
        out.append(a)
        i += 1
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--compile-commands", required=True)
    p.add_argument("--reference", required=True)
    p.add_argument("--args-dir", required=True)
    p.add_argument("--ok", required=True)
    p.add_argument("--harness-macros", nargs="*", default=[])
    a = p.parse_args(argv)

    db = json.loads(Path(a.compile_commands).read_text())
    ref = Path(a.reference).resolve()
    hits = [e for e in db if (Path(e["directory"]) / e["file"]).resolve() == ref]
    if len(hits) != 1:
        print(f"check_cbmc_flags: {len(hits)} entries for {ref} in {a.compile_commands}", file=sys.stderr)
        return 1
    ref_args = shlex.split(hits[0].get("command") or " ".join(hits[0]["arguments"]))[1:]
    want = flags(ref_args, str(ref), set())

    logs = sorted(Path(a.args_dir).glob("*.args"))
    if not logs:
        print(f"check_cbmc_flags: no *.args in {a.args_dir}", file=sys.stderr)
        return 1
    bad = 0
    for log in logs:
        got = flags(log.read_text().splitlines(), "", set(a.harness_macros))
        if got != want:
            bad += 1
            only_got = [x for x in got if x not in want]
            only_want = [x for x in want if x not in got]
            print(f"check_cbmc_flags: {log.name}: the flags differ from {ref.name}\n"
                  f"  only in goto-cc: {only_got}\n  only in testbinary: {only_want}\n"
                  f"  order differs: {not only_got and not only_want}", file=sys.stderr)
    if bad:
        return 1
    Path(a.ok).write_text(f"{len(logs)} harness compiles have the flags of {ref.name}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
