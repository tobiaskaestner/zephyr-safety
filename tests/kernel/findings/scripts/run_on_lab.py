#!/usr/bin/env python3
# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""Run one built finding app on the NUCLEO-G474RE in the lab.

Steps:

1. Read findings-build.json of the build directory (scripts/build.py writes
   it). A build from a tree with changes is "unpinned" in the record.
2. Sync the repo clone on the lab host with a git bundle (never a push):
   git bundle create, scp, git fetch <bundle> <branch>, git merge --ff-only.
   The capture script on the lab host is thus a committed version.
3. Copy the image and the openocd configuration of the board (from the
   Zephyr tree of the build) to /wrk/z/lab-findings/runs/<run id>/.
4. Run scripts/lab_capture.py on the lab host. It takes the board lock,
   flashes, and saves the console until the end of the suite or the time
   limit. If the lock is busy, wait and try again.
5. Copy the console log back and write record.json (here and on the lab
   host): revisions, app, scenario, Kconfig values, the result lines and the
   ztest summary.

Example:
  scripts/run_on_lab.py build-findings.p7_c-nucleo_g474re --timeout 300
"""

import argparse
import datetime
import json
import re
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[3]
BRANCH = "tkaestner/finding-apps"
LAB = "tobias@cos-workstation"
LAB_ROOT = "/wrk/z/lab-findings"
LAB_REPO = f"{LAB_ROOT}/repo"
LAB_PY = f"{LAB_ROOT}/.venv/bin/python"
NOTES = Path("/wrk/z/ws-safety/claude/kernel-unit/finding-apps/runs")
EXIT_BUSY = 75


def sh(cmd, **kw):
    return subprocess.run(cmd, check=True, text=True, capture_output=True, **kw).stdout.strip()


def ssh(command, check=True):
    return subprocess.run(["ssh", "-o", "BatchMode=yes", LAB, command], text=True,
                          capture_output=True, check=check)


def scp(src, dst):
    subprocess.run(["scp", "-q", "-o", "BatchMode=yes", src, dst], check=True)


def sync_lab_repo():
    """Bring the lab clone to the local branch head with a bundle. Return its rev."""
    head = sh(["git", "-C", str(REPO), "rev-parse", BRANCH])
    r = ssh(f"git -C {LAB_REPO} rev-parse HEAD", check=False)
    if r.returncode == 0 and r.stdout.strip() == head:
        return head
    with tempfile.TemporaryDirectory() as tmp:
        bundle = Path(tmp) / "finding-apps.bundle"
        sh(["git", "-C", str(REPO), "bundle", "create", str(bundle), BRANCH])
        scp(str(bundle), f"{LAB}:{LAB_ROOT}/finding-apps.bundle")
    b = f"{LAB_ROOT}/finding-apps.bundle"
    if r.returncode != 0:
        ssh(f"git clone -q -b {BRANCH} {b} {LAB_REPO}")
    else:
        ssh(f"git -C {LAB_REPO} fetch -q {b} {BRANCH} && "
            f"git -C {LAB_REPO} merge -q --ff-only FETCH_HEAD")
    lab_head = ssh(f"git -C {LAB_REPO} rev-parse HEAD").stdout.strip()
    if lab_head != head:
        sys.exit(f"run_on_lab.py: the lab clone is at {lab_head}, expected {head}")
    return head


def parse_log(text):
    results, summary, invalid = [], [], []
    for line in text.splitlines():
        if re.match(r"^FINDING [^:]+: ", line):
            results.append(line)
            if ": INVALID " in line:
                invalid.append(line)
        elif re.match(r"^\s*- (PASS|FAIL|SKIP) - \[", line) or line.startswith(
                ("SUITE ", "PROJECT EXECUTION")):
            summary.append(line.strip())
    return results, summary, invalid


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("build", help="build directory (from scripts/build.py)")
    ap.add_argument("--timeout", type=float, default=300, help="console time limit (s)")
    ap.add_argument("--busy-wait", type=float, default=120,
                    help="wait between tries if the board lock is busy (s)")
    ap.add_argument("--busy-tries", type=int, default=30)
    ap.add_argument("--echo", action="store_true")
    args = ap.parse_args()

    build = Path(args.build).resolve()
    info = json.loads((build / "findings-build.json").read_text())
    elf = build / "zephyr" / "zephyr.elf"
    cfg = Path(info["zephyr"]) / "boards" / "st" / "nucleo_g474re" / "support" / "openocd.cfg"
    if info["board"] != "nucleo_g474re":
        sys.exit("run_on_lab.py: only nucleo_g474re is in the lab")

    now = datetime.datetime.now(datetime.timezone.utc)
    run_id = now.strftime("%Y%m%dT%H%M%SZ") + "-" + info["scenario"]
    lab_dir = f"{LAB_ROOT}/runs/{run_id}"
    local_dir = NOTES / run_id
    local_dir.mkdir(parents=True, exist_ok=True)

    lab_rev = sync_lab_repo()
    ssh(f"mkdir -p {lab_dir}")
    for src in (elf, cfg, build / "findings-build.json"):
        scp(str(src), f"{LAB}:{lab_dir}/")

    cmd = " ".join([
        "cd", LAB_REPO, "&&", LAB_PY, "tests/kernel/findings/scripts/lab_capture.py",
        "--elf", f"{lab_dir}/zephyr.elf", "--log", f"{lab_dir}/console.log",
        "--openocd-cfg", f"{lab_dir}/openocd.cfg", "--timeout", str(args.timeout),
        "--holder", shlex.quote(f"finding-apps {run_id}"),
    ] + (["--echo"] if args.echo else []))

    for attempt in range(args.busy_tries):
        t0 = time.monotonic()
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", LAB, cmd], text=True,
                           capture_output=not args.echo)
        if r.returncode != EXIT_BUSY:
            break
        print(f"run_on_lab.py: board lock busy, try {attempt + 1}, wait {args.busy_wait} s",
              flush=True)
        time.sleep(args.busy_wait)
    else:
        sys.exit("run_on_lab.py: the board lock stayed busy")

    end = {"end": "unknown"}
    if r.stdout:
        for line in r.stdout.splitlines()[::-1]:
            if line.startswith("{"):
                end = json.loads(line)
                break

    scp(f"{LAB}:{lab_dir}/console.log", str(local_dir / "console.log"))
    scp(f"{LAB}:{lab_dir}/console.log.flash", str(local_dir / "console.log.flash"))
    text = (local_dir / "console.log").read_text(errors="replace")
    results, summary, invalid = parse_log(text)

    record = {
        "run_id": run_id,
        "started": now.isoformat(timespec="seconds"),
        "duration_s": round(time.monotonic() - t0, 1),
        "app": info["app"],
        "scenario": info["scenario"],
        "board": info["board"],
        "pinned": info["pinned"],
        "status": "pinned" if info["pinned"] else "unpinned",
        "worktree_rev": info["rev"],
        "worktree_dirty": info["dirty"],
        "zephyr_rev": info["zephyr_rev"],
        "zephyr_dirty": info["zephyr_dirty"],
        "lab_repo_rev": lab_rev,
        "kconfig": info["kconfig"],
        "probe": "STLINK-V3 0042003F3433510A37363934",
        "console": "/dev/serial/by-id/usb-STMicroelectronics_STLINK-V3_"
                   "0042003F3433510A37363934-if02",
        "end": end.get("end"),
        "capture_s": end.get("seconds"),
        "results": results,
        "invalid": invalid,
        "ztest": summary,
        "lab_dir": lab_dir,
        "local_dir": str(local_dir),
    }
    (local_dir / "record.json").write_text(json.dumps(record, indent=2) + "\n")
    scp(str(local_dir / "record.json"), f"{LAB}:{lab_dir}/record.json")

    print(f"run {run_id}: end={record['end']} status={record['status']}")
    for line in results:
        if not line.startswith("FINDING-APP"):
            print("  " + line[:200])
    for line in summary:
        print("  " + line)
    print(f"  log: {local_dir}/console.log")


if __name__ == "__main__":
    main()
