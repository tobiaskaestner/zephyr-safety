#!/usr/bin/env python3
# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""Flash one image and save the console output (runs on the lab host).

run_on_lab.py calls this script over ssh, from a clone of the repo on the
lab host. The script:

1. takes the board lock with flock (non-blocking; exit code 75 if a
   campaign holds it, the lock is never broken),
2. opens the console (by its /dev/serial/by-id name) before the flash, so
   that the boot output is not lost,
3. flashes the image with openocd and selects the probe by its serial
   number,
4. saves the console lines until "PROJECT EXECUTION" (the end of ztest),
   a fatal "FINDING-APP ... END" line, or the time limit,
5. releases the lock.

The lock file holds the id of the holder as JSON while the script holds it,
as the latency tooling does.
"""

import argparse
import fcntl
import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

EXIT_BUSY = 75
END_MARKERS = ("PROJECT EXECUTION SUCCESSFUL", "PROJECT EXECUTION FAILED")


def take_lock(path, holder):
    f = open(path, "a+")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        f.seek(0)
        text = f.read()
        f.close()
        print(f"LOCK BUSY {path}: {text or '(no holder text)'}", flush=True)
        sys.exit(EXIT_BUSY)
    f.seek(0)
    f.truncate()
    json.dump({"id": holder, "pid": os.getpid(), "host": platform.node(),
               "board": "nucleo_g474re"}, f)
    f.flush()
    return f


def drop_lock(f):
    f.seek(0)
    f.truncate()
    f.close()


def capture(args):
    import serial

    out = Path(args.log)
    out.parent.mkdir(parents=True, exist_ok=True)
    ser = serial.Serial(args.port, 115200, timeout=0.2, exclusive=True)
    ser.reset_input_buffer()

    flash_cmd = ["openocd", "-f", args.openocd_cfg, "-c", f"adapter serial {args.probe}",
                 "-c", f"program {args.elf} verify reset exit"]
    flash = subprocess.Popen(flash_cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    flash_log = b""
    t0 = time.monotonic()
    deadline = t0 + args.timeout
    end = "timeout"
    buf = b""
    fatal = False
    begun = False  # an end marker counts only after the BEGIN line of the new image
    try:
        with out.open("w") as f:
            while time.monotonic() < deadline:
                buf += ser.read(4096)
                while b"\n" in buf:
                    raw, buf = buf.split(b"\n", 1)
                    line = raw.decode(errors="replace").rstrip("\r")
                    f.write(line + "\n")
                    f.flush()
                    if args.echo:
                        print(line, flush=True)
                    if line.startswith("FINDING-APP") and " BEGIN" in line:
                        begun = True
                    if not begun:
                        continue
                    if " test=fatal " in line:
                        fatal = True
                    if line.startswith(END_MARKERS):
                        end = line.strip()
                    elif fatal and line.startswith("FINDING-APP") and line.endswith("END"):
                        end = "fatal"
                if end != "timeout":
                    break
                if flash is not None and flash.poll() is not None:
                    flash_log += flash.stdout.read()
                    if flash.returncode != 0:
                        end = f"flash failed ({flash.returncode})"
                        break
                    flash = None
    finally:
        ser.close()
        if flash is not None:
            flash.wait()
            flash_log += flash.stdout.read()
    Path(str(out) + ".flash").write_bytes(flash_log)
    return end, round(time.monotonic() - t0, 1)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--elf", required=True)
    ap.add_argument("--log", required=True)
    ap.add_argument("--openocd-cfg", required=True)
    ap.add_argument("--probe", default="0042003F3433510A37363934")
    ap.add_argument("--port", default="/dev/serial/by-id/"
                    "usb-STMicroelectronics_STLINK-V3_0042003F3433510A37363934-if02")
    ap.add_argument("--lock", default="/wrk/z/lab-kernel-latency/.lab/locks/"
                    "board-nucleo_g474re.lock")
    ap.add_argument("--holder", default="finding-apps")
    ap.add_argument("--timeout", type=float, default=300)
    ap.add_argument("--echo", action="store_true")
    args = ap.parse_args()

    if "/dev/ttyACM" in args.port:
        sys.exit("use the /dev/serial/by-id name of the console")

    lock = take_lock(args.lock, args.holder)
    try:
        end, secs = capture(args)
    finally:
        drop_lock(lock)
    print(json.dumps({"end": end, "seconds": secs}), flush=True)
    sys.exit(0 if end.startswith("PROJECT EXECUTION") or end == "fatal" else 1)


if __name__ == "__main__":
    main()
