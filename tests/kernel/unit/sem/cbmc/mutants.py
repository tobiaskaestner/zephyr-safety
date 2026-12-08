#!/usr/bin/env python3
# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0
"""Run code mutants of kernel/sem.c against the CBMC harness.

Usage: mutants.py [--sem-c FILE] [--out DIR] [--models lp64,ilp32] [--list] [NAME ...]

For each mutant, the tool writes a changed copy of sem.c to <out>/src/<fn>/<name>.c (fn: give or take, see
mutants.txt). Then it runs twister once in build-only mode for the scenarios
kernel.unit.sem.cbmc.<poll>.<model> (4 builds, or 2 with --models lp64). The CMake configure of a build
reads the folder <out>/src (KERNEL_UNIT_CBMC_MUTANT_DIR) and makes one CBMC set for each copy, beside the set of the
original sem.c (cmake/modules/kernel_unit.cmake, kernel_unit_cbmc()). The tool reads the results (cbmc.json) from the build
folders. The Zephyr tree does not change.

A mutant is killed if, in at least one configuration (poll, model, rtc of its function), the set of failed
properties is not the set of the original sem.c. It survives if the sets are the same everywhere. It is
not-applicable if a text pattern of the mutant does not match the sem.c exactly once (a sem.c of another Zephyr
commit): this is a verdict, not an error. A build that fails (for example CBMC or goto-cc cannot process a
mutant) is an error.

--models: the data models that the tool builds. Default: lp64 and ilp32 on an x86 host, lp64 on another host
(the ILP32 build needs gcc -m32). A mutant that only the ILP32 configurations kill survives on another host.

The patterns match the sem.c of Zephyr v4.5.0 (41d10b59730) and the sem.c of the older Zephyr 770fdef1567. They
differ in the lock only: v4.5.0 has "struct k_spinlock *lock = sem_spinlock_get(sem);" and "lock", 770fdef1567
has "&sem_lock". A pattern writes the lock expression as LOCK_TOKEN, and apply() replaces it by the expression
of the sem.c. The names, the function and the expected verdict of each mutant are in mutants.txt.

Environment: ZEPHYR_BASE and CBMC_WS (the west workspace of the tree, where twister runs; default the folder above
the repo), CBMC_BUILD (default <repo>/build/cbmc-sem).

Output, in --out (default $CBMC_BUILD/mutants):

    src/<fn>/<name>.c      the mutant
    twister/               the twister output (the builds)
    twister-command.txt    the twister command
    twister.log            the output of twister
    <name>/result.json     verdict, expected, the configurations and the failed properties that differ from
                           the original

Exit status: 0 if each verdict is the expected one (mutants.txt), 1 if not, 2 for an error.
"""

import argparse
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[4]
WS = Path(os.environ.get("CBMC_WS") or REPO.parent)

# The token of the lock expression in the patterns (see apply()).
LOCK_TOKEN = "@LOCK@"

GIVE_LOCK = ("k_spinlock_key_t key = k_spin_lock(@LOCK@);\n\tbool resched;\n\n"
             "\tSYS_PORT_TRACING_OBJ_FUNC_ENTER(k_sem, give")
INC = "sem->count += (sem->count != sem->limit) ? 1U : 0U;"
ELSE = INC + "\n\t\tresched = sem_handle_poll_events(sem);"
GIVE_UNLOCK = "k_spin_unlock(@LOCK@, key);\n\t}\n\n\tSYS_PORT_TRACING_OBJ_FUNC_EXIT(k_sem, give"
TAKE_LOCK = ("k_spinlock_key_t key = k_spin_lock(@LOCK@);\n\n"
             "\tSYS_PORT_TRACING_OBJ_FUNC_ENTER(k_sem, take")
OTHER_LOCK = "static struct k_spinlock other_lock;\n\t"

# name -> [(old, new), ...]: each old text must occur exactly once in sem.c.
MUTANTS = {
    "give_unlock_wrong_key": [(GIVE_UNLOCK, "key.key++; " + GIVE_UNLOCK)],
    "give_lt_instead_of_ne": [("(sem->count != sem->limit)", "(sem->count < sem->limit)")],
    "give_no_limit": [("(sem->count != sem->limit) ? 1U : 0U", "1U")],
    "give_poll_after_wake": [("\t\tresched = true;\n\t} else {\n\t\tsem->count +=",
                              "\t\tresched = true; (void)sem_handle_poll_events(sem);\n"
                              "\t} else {\n\t\tsem->count +=")],
    "give_wake_retval": [("z_sched_wake(&sem->wait_q, 0, NULL)", "z_sched_wake(&sem->wait_q, -EAGAIN, NULL)")],
    "give_always_unlock": [("if (unlikely(resched)) {", "if (0) {")],
    "poll_wrong_state": [("K_POLL_STATE_SEM_AVAILABLE);\n#else", "K_POLL_STATE_NOT_READY);\n#else")],
    "give_cap16": [("(sem->count != sem->limit) ? 1U : 0U",
                    "(sem->count != sem->limit && sem->count != 0xFFFFU) ? 1U : 0U")],
    "give_trunc16": [(INC, "sem->count = (unsigned short)(sem->count + ((sem->count != sem->limit) ? 1U : 0U));")],
    "give_int_cmp": [("(sem->count != sem->limit)", "((int)sem->count < (int)sem->limit)")],
    "give_long_cmp_ilp32": [("(sem->count != sem->limit)",
                             "(sem->count > sem->limit || (long)sem->count < (long)sem->limit)")],
    "give_limit0_increments": [("(sem->count != sem->limit)", "(sem->count != sem->limit || sem->limit == 0U)")],
    "give_read_before_lock": [(GIVE_LOCK, "unsigned int cnt = sem->count;\n\t" + GIVE_LOCK),
                              (INC, "sem->count = cnt + ((cnt != sem->limit) ? 1U : 0U);")],
    "give_count_after_unlock": [(ELSE, "resched = false;"),
                                (GIVE_UNLOCK, "k_spin_unlock(@LOCK@, key);\n\t\t" + INC +
                                 "\n\t\t(void)sem_handle_poll_events(sem);\n\t}\n\n"
                                 "\tSYS_PORT_TRACING_OBJ_FUNC_EXIT(k_sem, give")],
    "give_poll_before_inc": [(ELSE, "resched = sem_handle_poll_events(sem);\n\t\t" + INC)],
    "give_wake_data": [("z_sched_wake(&sem->wait_q, 0, NULL)", "z_sched_wake(&sem->wait_q, 0, sem)")],
    "give_resched_count1": [("resched = sem_handle_poll_events(sem);\n\t}\n\n\tif (unlikely",
                             "resched = sem_handle_poll_events(sem) || sem->count == 1U;\n\t}\n\n\tif (unlikely")],
    # sem.c locks another spinlock
    "give_other_lock": [(GIVE_LOCK, GIVE_LOCK.replace("k_spinlock_key_t key = k_spin_lock(@LOCK@);",
                                                      OTHER_LOCK + "k_spinlock_key_t key = k_spin_lock(&other_lock);"))],
    # a hand-over also increments the count (the code twin of the model mutant give_counts; row G4)
    "give_wake_also_counts": [("\t\tresched = true;\n\t} else {", "\t\t" + INC + "\n\t\tresched = true;\n\t} else {")],
    # z_reschedule() gets another key (the key check of the ReleaseCall "resched"; row G5)
    "give_resched_wrong_key": [("if (unlikely(resched)) {\n\t\tz_reschedule(@LOCK@, key);",
                                "if (unlikely(resched)) {\n\t\tkey.key++; z_reschedule(@LOCK@, key);")],
    "take_busy_no_unlock": [("\tif (K_TIMEOUT_EQ(timeout, K_NO_WAIT)) {\n\t\tk_spin_unlock(@LOCK@, key);",
                             "\tif (K_TIMEOUT_EQ(timeout, K_NO_WAIT)) {\n")],
    "take_ebusy_eagain": [("ret = -EBUSY;", "ret = -EAGAIN;")],
    "take_pend_forever": [("&sem->wait_q, timeout);", "&sem->wait_q, K_FOREVER);")],
    "take_unlock_then_pend": [("ret = z_pend_curr(@LOCK@, key,",
                               "k_spin_unlock(@LOCK@, key); ret = z_pend_curr(@LOCK@, key,")],
    "take_count_dec_outside_lock": [(TAKE_LOCK, "if (sem->count > 0U) { sem->count--; return 0; }\n\t" + TAKE_LOCK)],
    # sem.c locks another spinlock
    "take_other_lock": [(TAKE_LOCK, TAKE_LOCK.replace("k_spinlock_key_t key = k_spin_lock(@LOCK@);",
                                                      OTHER_LOCK + "k_spinlock_key_t key = k_spin_lock(&other_lock);"))],
    # z_pend_curr() gets another finite timeout
    "take_pend_other_ticks": [("&sem->wait_q, timeout);", "&sem->wait_q, K_TICKS(5));")],
    # take decides on a count read before the lock (stale read; the twin of give_read_before_lock; row T5)
    "take_read_before_lock": [(TAKE_LOCK, "unsigned int cnt = sem->count;\n\t" + TAKE_LOCK),
                              ("if (likely(sem->count > 0U)) {\n\t\tsem->count--;",
                               "if (likely(cnt > 0U)) {\n\t\tsem->count = cnt - 1U;")],
    # take drops the return value of the wait (TakeReturn: obs.ret = swapRet; row T11)
    "take_pend_ret_ignored": [("ret = z_pend_curr(@LOCK@, key, &sem->wait_q, timeout);",
                               "(void)z_pend_curr(@LOCK@, key, &sem->wait_q, timeout);\n\tret = 0;")],
    # equal to the original in the harness: no CONFIG_ASSERT
    "take_isr_assert_removed": [("__ASSERT(((arch_is_in_isr() == false) ||", "__ASSERT(((true) ||")],
}



class ListError(ValueError):
    pass


def read_mutants(path=HERE / "mutants.txt"):
    """[(name, fn, commit, expected verdict)] of mutants.txt."""
    out = []
    for n, raw in enumerate(Path(path).read_text().splitlines(), 1):
        w = raw.split()
        if not w or w[0].startswith("#"):
            continue
        if len(w) != 4 or w[1] not in ("give", "take") or w[3] not in ("killed", "survived", "not-applicable"):
            raise ListError(f"{path}:{n}: <name> <give|take> <commit> <killed|survived|not-applicable>")
        out.append(tuple(w))
    return out


def read_configs(fn, path=HERE / "configs.txt"):
    """[(poll, model, rtc)] of the configurations of fn."""
    return [tuple(w[1:4]) for w in (ln.split() for ln in Path(path).read_text().splitlines())
            if w and not w[0].startswith("#") and w[0] == fn]


def lock_expression(text):
    """The expression of the semaphore lock in this sem.c: "lock" if sem_spinlock_get() gives it (v4.5.0), else
    "&sem_lock" (770fdef1567)."""
    return "lock" if "sem_spinlock_get(sem)" in text else "&sem_lock"


def apply(text, edits):
    """The mutated text, or None if an old text does not occur exactly once."""
    lock = lock_expression(text)
    for old, new in edits:
        old, new = old.replace(LOCK_TOKEN, lock), new.replace(LOCK_TOKEN, lock)
        if text.count(old) != 1:
            return None
        text = text.replace(old, new)
    return text


def failures(cbmc_json):
    """The set of failed properties of a cbmc.json (--json-ui). A harness property: its message (the ids move
    when the code changes). A built-in check: function and kind, and the text before ' in <expression>' (the
    expression changes with the mutant)."""
    out = set()
    for item in json.loads(Path(cbmc_json).read_text()):
        for r in item.get("result", []):
            if r["status"] != "FAILURE":
                continue
            pid, text = r["property"], r["description"]
            if ".assertion." in pid:
                out.add(text)
            else:
                out.add(f"{pid.rsplit('.', 1)[0]}: {text.split(' in ')[0]}")
    return out


def scenario(poll, model):
    return f"kernel.unit.sem.cbmc.{poll}.{model}"


def default_models():
    return ["lp64", "ilp32"] if platform.machine() in ("x86_64", "AMD64") else ["lp64"]


def build(zephyr, workspace, sem_c, out, scenarios):
    """One twister run (build only) for the scenarios, with the mutant folder and the unit source."""
    twister = [sys.executable, str(zephyr / "scripts" / "twister"), "-T", str(REPO / "tests/kernel/unit/sem"),
               "-p", "unit_testing", f"-x=ZEPHYR_MODULES={REPO}",
               f"-x=KERNEL_UNIT_CBMC_SEM_C={sem_c}", f"-x=KERNEL_UNIT_CBMC_MUTANT_DIR={out / 'src'}"]
    for s in scenarios:
        twister += ["-s", s]
    twister += ["--build-only", "-j", "1", "-O", str(out / "twister"), "--clobber-output"]
    env = {k: v for k, v in os.environ.items() if k != "ZEPHYR_BASE"}
    env["ZEPHYR_BASE"] = str(zephyr)
    (out / "twister-command.txt").write_text(
        f"cd {shlex.quote(str(workspace))} && env -u ZEPHYR_BASE ZEPHYR_BASE={shlex.quote(str(zephyr))} "
        f"{shlex.join(twister)}\n")
    with open(out / "twister.log", "w") as f:
        rc = subprocess.run(twister, cwd=workspace, env=env, stdout=f, stderr=subprocess.STDOUT).returncode
    if rc != 0:
        tail = (out / "twister.log").read_text().strip()[-600:]
        raise RuntimeError(f"twister build failed (exit status {rc}, log {out / 'twister.log'}): {tail}")


def result_file(out, poll, model, set_name, fn, rtc):
    """The cbmc.json of one run in the build of a scenario."""
    hits = list((out / "twister").glob(f"**/{scenario(poll, model)}/cbmc/{set_name}/{fn}-{rtc}/cbmc.json"))
    if len(hits) != 1:
        raise RuntimeError(f"{len(hits)} results for {scenario(poll, model)} {set_name} {fn}-{rtc}")
    return hits[0]


def judge(name, fn, models, out, applicable):
    """The result dict (verdict, killed_in, configs, differences) of one mutant."""
    if not applicable:
        return {"mutant": name, "fn": fn, "verdict": "not-applicable", "killed_in": 0, "configs": 0,
                "differences": {}, "reason": "a pattern of the mutant does not match sem.c exactly once"}
    diffs = {}
    cfgs = [c for c in read_configs(fn) if c[1] in models]
    for poll, model, rtc in cfgs:
        base = failures(result_file(out, poll, model, "original", fn, rtc))
        got = failures(result_file(out, poll, model, name, fn, rtc))
        if got != base:
            diffs[f"{poll}-{model}-{rtc}"] = {"added": sorted(got - base), "removed": sorted(base - got)}
    return {"mutant": name, "fn": fn, "verdict": "killed" if diffs else "survived", "killed_in": len(diffs),
            "configs": len(cfgs), "differences": diffs}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("names", nargs="*", metavar="NAME", help="the mutants to run (default: all of mutants.txt)")
    p.add_argument("--sem-c", help="the sem.c to mutate (default: $ZEPHYR_BASE/kernel/sem.c)")
    p.add_argument("--out", help="the output folder (default: $CBMC_BUILD/mutants)")
    p.add_argument("--models", help="comma separated data models (default: by the host)")
    p.add_argument("--list", action="store_true", help="list the mutants and stop")
    args = p.parse_args(argv)
    rows = read_mutants()
    missing = sorted({r[0] for r in rows} ^ set(MUTANTS))
    if missing:
        print(f"error: mutants.txt and MUTANTS differ: {', '.join(missing)}", file=sys.stderr)
        return 2
    if args.list:
        for r in rows:
            print(" ".join(r))
        return 0
    unknown = [n for n in args.names if n not in MUTANTS]
    if unknown:
        print(f"error: unknown mutant(s): {', '.join(unknown)}", file=sys.stderr)
        return 2
    models = args.models.split(",") if args.models else default_models()
    zephyr = Path(os.environ.get("ZEPHYR_BASE") or WS / "zephyr")
    workspace = WS
    sem_c = Path(args.sem_c).resolve() if args.sem_c else zephyr / "kernel" / "sem.c"
    build_dir = Path(os.environ.get("CBMC_BUILD") or REPO / "build" / "cbmc-sem")
    out = Path(args.out) if args.out else build_dir / "mutants"
    if (out / "src").exists():
        shutil.rmtree(out / "src")
    original = sem_c.read_text()
    chosen = [r for r in rows if not args.names or r[0] in args.names]
    applicable = {}
    for name, fn, _commit, _expected in chosen:
        text = apply(original, MUTANTS[name])
        applicable[name] = text is not None
        if text is not None:
            (out / "src" / fn).mkdir(parents=True, exist_ok=True)
            (out / "src" / fn / f"{name}.c").write_text(text)
    (out / "src").mkdir(parents=True, exist_ok=True)
    fns = sorted({r[1] for r in chosen})
    scenarios = sorted({scenario(c[0], c[1]) for fn in fns for c in read_configs(fn) if c[1] in models})
    t0 = time.monotonic()
    bad = 0
    try:
        build(zephyr, workspace, sem_c, out, scenarios)
        secs = round(time.monotonic() - t0, 1)
        for name, fn, commit, expected in chosen:
            res = judge(name, fn, models, out, applicable[name])
            res.update(expected=expected, seconds=secs)
            (out / name).mkdir(parents=True, exist_ok=True)
            (out / name / "result.json").write_text(json.dumps(res, indent=2, sort_keys=True) + "\n")
            note = "" if res["verdict"] == expected else f"  UNEXPECTED (expected {expected})"
            where = f" ({res['killed_in']}/{res['configs']} configurations)" if res["configs"] else ""
            print(f"{name}: {res['verdict']}{where}{note}", flush=True)
            bad += res["verdict"] != expected
    except RuntimeError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
