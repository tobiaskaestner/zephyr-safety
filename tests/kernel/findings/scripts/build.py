#!/usr/bin/env python3
# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""Build one scenario of a finding app.

The build uses the Zephyr tree of the west workspace (west topdir must be
/wrk/z/ws-safety by default) and the Zephyr SDK. The script removes
ZEPHYR_BASE from the environment and then sets it explicitly. Before the
build, the script waits until no TLC model checker runs (the host has little
memory). The build directory is build-<scenario>-<board> in the worktree.

The script writes findings-build.json into the build directory: the git
revision of the worktree, a flag for local changes, the Zephyr revision and
the Kconfig values that the run record needs.

Example:
  scripts/build.py p7_c findings.p7_c.use_switch --board nucleo_g474re
"""

import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
FINDINGS = HERE.parent
REPO = FINDINGS.parents[2]

KCONFIG_KEYS = [
    "CONFIG_BOARD_TARGET", "CONFIG_USE_SWITCH", "CONFIG_TICKLESS_KERNEL",
    "CONFIG_SYS_CLOCK_TICKS_PER_SEC", "CONFIG_SYS_CLOCK_HW_CYCLES_PER_SEC",
    "CONFIG_ASSERT", "CONFIG_SPIN_VALIDATE", "CONFIG_WAITQ_SCALABLE",
    "CONFIG_WAITQ_SIMPLE", "CONFIG_SWAP_NONATOMIC", "CONFIG_PREEMPT_ENABLED",
    "CONFIG_TIMESLICING", "CONFIG_ZTEST_THREAD_PRIORITY", "CONFIG_FA_TRIALS",
    "CONFIG_FA_WATCH_LIMIT_MS", "CONFIG_FA_SPARE_AFTER_US", "CONFIG_FA_RACE",
    "CONFIG_FA_RACE_LIMIT_S", "CONFIG_FA_RACE_MAX_HITS", "CONFIG_FA_RACE_PERIOD_US",
    "CONFIG_FA_RACE_JITTER_US", "CONFIG_FA_RACE_WORK_CYC", "CONFIG_SPEED_OPTIMIZATIONS",
    "CONFIG_SIZE_OPTIMIZATIONS",
]


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True,
                          capture_output=True, text=True).stdout.strip()


def tree_state(repo):
    rev = git(repo, "rev-parse", "HEAD")
    dirty = git(repo, "status", "--porcelain") != ""
    return rev, dirty


def wait_for_tlc():
    """Wait until no TLC (java tlc2.TLC) runs."""
    while True:
        r = subprocess.run(["pgrep", "-f", "tlc2[.]TLC"], capture_output=True)
        if r.returncode != 0:
            return
        print("build.py: TLC runs, wait 30 s", flush=True)
        time.sleep(30)


def read_kconfig(build_dir):
    values = {}
    cfg = build_dir / "zephyr" / ".config"
    for line in cfg.read_text().splitlines():
        m = re.match(r"^(CONFIG_\w+)=(.*)$", line)
        if m and m.group(1) in KCONFIG_KEYS:
            values[m.group(1)] = m.group(2).strip('"')
        m = re.match(r"^# (CONFIG_\w+) is not set$", line)
        if m and m.group(1) in KCONFIG_KEYS:
            values[m.group(1)] = "n"
    return values


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("app", help="app directory below tests/kernel/findings, for example p7_c")
    ap.add_argument("scenario", help="scenario of testcase.yaml, for example findings.p7_c")
    ap.add_argument("--board", default="nucleo_g474re")
    ap.add_argument("--zephyr", default="/wrk/z/ws-safety/zephyr")
    ap.add_argument("--topdir", default="/wrk/z/ws-safety")
    ap.add_argument("--sdk", default=str(Path.home() / "zephyr-sdk-1.0.1"))
    ap.add_argument("--jobs", default="2")
    ap.add_argument("--no-wait", action="store_true", help="do not wait for TLC")
    ap.add_argument("-x", "--extra", action="append", default=[],
                    help="extra CMake argument (makes the build unpinned)")
    args = ap.parse_args()

    env = dict(os.environ)
    env.pop("ZEPHYR_BASE", None)
    topdir = subprocess.run(["west", "topdir"], cwd=args.zephyr, env=env, check=True,
                            capture_output=True, text=True).stdout.strip()
    if topdir != args.topdir:
        sys.exit(f"build.py: west topdir is {topdir}, expected {args.topdir}")
    env["ZEPHYR_BASE"] = args.zephyr
    env["ZEPHYR_SDK_INSTALL_DIR"] = args.sdk
    env["ZEPHYR_TOOLCHAIN_VARIANT"] = "zephyr"

    board_dir = args.board.replace("/", "_")
    build_dir = REPO / f"build-{args.scenario}-{board_dir}"
    app_dir = FINDINGS / args.app

    if not args.no_wait:
        wait_for_tlc()

    rev, dirty = tree_state(REPO)
    zrev, zdirty = git(args.zephyr, "rev-parse", "HEAD"), False
    zdirty = git(args.zephyr, "status", "--porcelain", "--untracked-files=no") != ""

    cmd = ["west", "build", "-p", "always", "-b", args.board, "-d", str(build_dir),
           "-s", str(app_dir), "-T", args.scenario, f"-o=-j{args.jobs}"]
    if args.extra:
        cmd += ["--", *args.extra]
    print("build.py:", " ".join(cmd), flush=True)
    t0 = time.monotonic()
    subprocess.run(cmd, cwd=args.topdir, env=env, check=True)

    info = {
        "app": args.app,
        "scenario": args.scenario,
        "board": args.board,
        "built": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "build_s": round(time.monotonic() - t0, 1),
        "worktree": str(REPO),
        "rev": rev,
        "dirty": dirty,
        "zephyr": args.zephyr,
        "zephyr_rev": zrev,
        "zephyr_dirty": zdirty,
        "extra_cmake": args.extra,
        "pinned": not dirty and not zdirty and not args.extra,
        "kconfig": read_kconfig(build_dir),
    }
    (build_dir / "findings-build.json").write_text(json.dumps(info, indent=2) + "\n")
    print(f"build.py: {build_dir} rev={rev[:12]} dirty={dirty} pinned={info['pinned']}")


if __name__ == "__main__":
    main()
