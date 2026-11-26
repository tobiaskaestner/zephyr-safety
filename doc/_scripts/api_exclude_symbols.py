#!/usr/bin/env python3
# Copyright (c) 2026 inovex GmbH
#
# SPDX-License-Identifier: Apache-2.0
"""The Safety API's EXCLUDE_SYMBOLS: every internal name but the satisfying ones.

The Safety API leaves out internal symbols. With the patterns ``z_*``,
``Z_*`` and ``_*`` Doxygen cannot make an exception, but an internal symbol
whose doc comment carries a ``\\satisfies`` implements a requirement and must
be documented (doxygen_filter_kconfig.py --api-internals marks it). So this
script lists the internal names one by one instead: every identifier that
starts with ``z_``, ``Z_`` or ``_`` in the Safety API's input headers, less
the names of the satisfying internals. Doxygen matches a plain name as a whole
word, so ``z_fatal`` does not hide ``z_fatal_error``.

doc/CMakeLists.txt runs it at configure time and passes the list to the
Doxyfile.in as @SAFETY_API_EXCLUDE_SYMBOLS@. ``--inputs-out`` writes the
input headers, one per line, for CMAKE_CONFIGURE_DEPENDS.

Usage: api_exclude_symbols.py --doxyfile-in <Doxyfile.in> --zephyr-base <dir>
                              [--inputs-out <file>]
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from doxygen_filter_kconfig import lex, satisfying_internals  # noqa: E402

INTERNAL = re.compile(r"(?<![\w])(?:z_|Z_|_)\w*")
# Kept as patterns: what the old list held besides the internal prefixes.
ALWAYS = ["*.__unnamed__"]


def input_headers(doxyfile_in, zephyr_base):
    text = Path(doxyfile_in).read_text()
    m = re.search(r"^INPUT\s*=(.*?)(?=^\S)", text, re.M | re.S)
    paths = re.findall(r"@ZEPHYR_BASE@/(\S+\.h)\b", m.group(1) if m else "")
    return [Path(zephyr_base) / p for p in paths]


def exclude_list(headers):
    names, keep = set(), set()
    for h in headers:
        text = h.read_text(encoding="utf-8", errors="surrogateescape")
        names.update(n for n in INTERNAL.findall(text) if len(n) > 1)
        lines = re.findall(r"[^\n]*\n|[^\n]+$", text)
        comments, _ = lex(lines)
        keep.update(name for _c, name, _h, _e in satisfying_internals(lines, comments))
    return ALWAYS + sorted(names - keep), sorted(keep)


def main():
    ap = argparse.ArgumentParser(allow_abbrev=False)
    ap.add_argument("--doxyfile-in", required=True, type=Path)
    ap.add_argument("--zephyr-base", required=True, type=Path)
    ap.add_argument("--inputs-out", type=Path)
    args = ap.parse_args()
    headers = input_headers(args.doxyfile_in, args.zephyr_base)
    missing = [str(h) for h in headers if not h.is_file()]
    if missing:
        print(f"api_exclude_symbols: no such input: {', '.join(missing)}", file=sys.stderr)
        return 1
    excluded, kept = exclude_list(headers)
    if args.inputs_out:
        args.inputs_out.write_text("".join(f"{h}\n" for h in headers))
    print(f"api_exclude_symbols: {len(excluded)} names excluded, kept: {', '.join(kept)}",
          file=sys.stderr)
    print(" ".join(excluded))
    return 0


if __name__ == "__main__":
    sys.exit(main())
