#!/usr/bin/env python3
# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""Write tlc_report.xml: the results of a call of run_tlc.sh in the JUnit XML form (like twister_report.xml).

run_tlc.sh calls this script at the end, after it wrote results.tsv. The report has one testsuite for the call and
one testcase for each run (each row of results.tsv), in the order of the rows:

  classname  <suite>.<folder of the mc.yaml, with . for />.<module>, for example mc.kernel.sem.MCKSem
  name       the config
  time       the seconds of the run
  failure    an unexpected result: the message is the verdict, the text has the expected result, the result, the
             counts and the log file
  error      no result: TLC stopped with an error (result error) or the run has no row (result missing)
  properties of the testcase: expected, result, violated, distinct, depth, trace, lasso, workers, heap, tags

The properties of the testsuite: suite, folder, tags, exclude_tags (the selection of the call) and tla2tools
(the hash of the jar). results.tsv stays the source of the verdicts; the report only shows them in another form.

Usage: tlc_report.py <out> <suite dir> --suite S [--folder F] [--tags T] [--exclude-tags T] [--jar-hash H]
"""

import argparse
import datetime
import socket
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import mc_runs  # noqa: E402

CASE_PROPERTIES = ("expected", "result", "violated", "distinct", "depth", "trace", "lasso", "workers", "heap")
NAME = "tlc_report.xml"


def read_rows(tsv):
    lines = Path(tsv).read_text().splitlines()
    head = lines[0].split("\t")
    return [dict(zip(head, ln.split("\t"))) for ln in lines[1:] if ln]


def seconds(text):
    try:
        return float(text)
    except ValueError:
        return 0.0


def report(rows, suite, runs, selection, jar_hash="", stamp=None, host=None):
    """The XML tree of the rows of results.tsv. runs: id -> mc_runs.Run (for the folder and the tags)."""
    stamp = stamp or datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()
    top = ET.Element("testsuites")
    ts = ET.SubElement(top, "testsuite", name=f"tlc.{suite}", timestamp=stamp, hostname=host or socket.gethostname())
    props = ET.SubElement(ts, "properties")
    for key, value in [("suite", suite), *selection.items(), ("tla2tools", jar_hash)]:
        ET.SubElement(props, "property", name=key, value=value)
    failures = errors = 0
    total = 0.0
    for row in rows:
        run = runs.get(f"{row['module']}:{row['config']}")
        folder = run.folder.replace("/", ".") if run and run.folder else ""
        classname = ".".join(p for p in (suite, folder, row["module"]) if p)
        secs = seconds(row["seconds"])
        total += secs
        tc = ET.SubElement(ts, "testcase", classname=classname, name=row["config"], time=f"{secs:g}")
        cprops = ET.SubElement(tc, "properties")
        for key in CASE_PROPERTIES:
            ET.SubElement(cprops, "property", name=key, value=row.get(key, "-"))
        ET.SubElement(cprops, "property", name="tags", value=",".join(run.tags) if run else "")
        if not row["verdict"].startswith("UNEXPECTED"):
            continue
        detail = "\n".join([
            f"expected: {row['expected']}", f"result:   {row['result']}", f"violated: {row['violated']}",
            f"distinct: {row['distinct']}, depth: {row['depth']}, trace: {row['trace']}, lasso: {row['lasso']}",
            f"log:      {row['module']}_{row['config']}.log"])
        if row["result"] in ("error", "missing"):
            errors += 1
            ET.SubElement(tc, "error", message=row["verdict"], type=row["result"]).text = detail
        else:
            failures += 1
            ET.SubElement(tc, "failure", message=row["verdict"], type="unexpected").text = detail
    for el in (top, ts):
        el.set("tests", str(len(rows)))
        el.set("failures", str(failures))
        el.set("errors", str(errors))
        el.set("skipped", "0")
        el.set("time", f"{total:g}")
    ET.indent(top)
    return ET.ElementTree(top)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("out", type=Path, help="the output folder of run_tlc.sh (with results.tsv)")
    ap.add_argument("suite_dir", type=Path, help="the folder of the mc.yaml files")
    ap.add_argument("--suite", required=True)
    ap.add_argument("--folder", default="")
    ap.add_argument("--tags", default="")
    ap.add_argument("--exclude-tags", default="")
    ap.add_argument("--jar-hash", default="")
    args = ap.parse_args(argv)
    runs = {r.id: r for r in mc_runs.runs(args.suite_dir, None)}
    selection = {"folder": args.folder, "tags": args.tags, "exclude_tags": args.exclude_tags}
    tree = report(read_rows(args.out / "results.tsv"), args.suite, runs, selection, args.jar_hash)
    tree.write(args.out / NAME, encoding="utf-8", xml_declaration=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
