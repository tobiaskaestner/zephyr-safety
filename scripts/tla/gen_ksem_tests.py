#!/usr/bin/env python3
# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""Make unit tests of k_sem from the behaviors of the model KSem.

A reachability probe of verification/mc/kernel/sem/MCKSemReach.tla (Reach_*) is the negation of a
situation. TLC reports the probe as violated, and the counterexample is a
shortest behavior that reaches the situation. This tool turns each such
behavior into one ztest case for the unit harness of kernel/sem.c
(tests/kernel/unit/sem). The case runs on the reference fake of the
scheduler and on the real kernel/sched.c (the helpers ref_*() of test_sem.c).

Commands:

  record [<probe> ...]
      Runs TLC on verification/mc/kernel/sem/MCKSemGen.tla for each probe (all probes of PROBES, or
      the named ones). One probe is one run, with the alias Gen: the state of
      each step and the observation obs. The counterexample is written as
      JSON to tests/kernel/unit/sem/gen/<probe>.json. Needs TLA2TOOLS (the path of
      tla2tools.jar, the hash of scripts/tla/tla2tools.sha256).

  convert [-o <file>] [--check]
      Reads tests/kernel/unit/sem/gen/*.json and writes the C file (default
      tests/kernel/unit/sem/src/test_sem_gen.inc). With --check, it does not
      write: it compares the result with the file and exits with 1 if they
      differ. Prints, for each probe, "converted" or "not converted: <reason>".
      No TLC run.

The mapping of a behavior to a test:

  The harness has one real thread, ref_main. It calls the API. The model
  thread that runs first is ref_main. Another thread, an ISR or the
  scheduler (a timeout, an abort) can act only while ref_main waits in
  k_sem_take(): the fake runs these steps inside z_pend_curr() (see
  ref_env_thread() and the other ref_env_*() functions). A step of the
  behavior is one of:

  - a call of ref_main outside a wait: a direct call in the test body;
  - an ISR outside a wait: ref_run_isr();
  - a k_sem_take() of ref_main that waits: the call in the test body, with
    the steps up to the return (the resume step) as environment steps;
  - a call of another thread or of an ISR inside the wait: an environment
    step. Its function checks the observation of the step (return value,
    woken threads) and the state after the step (count, thread states, the
    running thread, the number of z_reschedule() calls);
  - a step of the scheduler: a timeout is ref_env_timeout(), an abort is
    ref_env_abort(). A selection needs no step: the fake selects itself.

  The behavior can end while ref_main waits (the woken thread does not run
  yet). The test then adds abort steps of the other threads (a completion)
  until ref_main runs. The model does not have these steps.

  If another thread waits in k_sem_take() (a second blocking caller), the
  harness cannot run it: it has one stack. The tool then uses the steps of
  the start of the behavior (init and waits) as set-up: sem_prepare() and
  ref_wait(), and the first thread that runs after them is ref_main. The
  calls of the set-up do not run.

  A behavior that the harness cannot run is "not converted" with the reason.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import textwrap
from dataclasses import dataclass, field
from pathlib import Path

TOOLS = Path(__file__).resolve().parent              # scripts/tla: this script and the pins
SPEC = TOOLS.parent.parent / "spec" / "tla"
REPO = SPEC.parent.parent
TRACES = REPO / "tests" / "kernel" / "unit" / "sem" / "gen"   # the recorded behaviors, next to the test app
MC = SPEC / "verification" / "mc" / "kernel" / "sem"
DEFAULT_OUT = REPO / "tests/kernel/unit/sem/src/test_sem_gen.inc"
TOOL_NAME = "scripts/tla/gen_ksem_tests.py"

# The probes: the configuration file (the base of the run) and a short
# description for the comment of the test. The group is the group of the
# API function that the last step of the behavior calls.
PROBES = {
    "Reach_AllThreadsWait": ("MCKSemReach_default.cfg", "all threads wait on the semaphore"),
    "Reach_IsrGivesToWaiter": ("MCKSemReach_default.cfg", "an ISR gives to a waiting thread"),
    "Reach_IsrTakeBusy": ("MCKSemReach_default.cfg", "an ISR takes with K_NO_WAIT and gets -EBUSY"),
    "Reach_ResetWakesTwo": ("MCKSemReach_default.cfg", "a reset wakes two waiting threads"),
    "Reach_TimeoutReturns": ("MCKSemReach_default.cfg", "a take returns -EAGAIN at its timeout"),
    "Reach_ReturnEagain": ("MCKSemReach_default.cfg", "a take returns -EAGAIN"),
    "Reach_ReturnOk": ("MCKSemReach_default.cfg", "a take returns 0 after a wait"),
    "Reach_GiveAtLimit": ("MCKSemReach_default.cfg", "a give at the limit does not change the count"),
    "Reach_InitRejected": ("MCKSemReach_default.cfg", "k_sem_init() rejects its arguments"),
    "Reach_WokenPreempts": ("MCKSemReach_default.cfg", "the thread that a give wakes preempts the giver"),
    "Reach_PollResched": ("MCKSemReach_poll.cfg", "with CONFIG_POLL, a give ends in z_reschedule()"),
}

# The Kconfig guard of a test, where the behavior depends on an option.
GUARDS = {
    "Reach_InitRejected": "!defined(CONFIG_NO_RUNTIME_CHECKS)",
    "Reach_PollResched": "defined(CONFIG_POLL) && !defined(CONFIG_KERNEL_UNIT_SEM_REAL_SCHED)",
}

# The values of the model (kernel/KSem.tla, kernel/Scheduler.tla).
NORET = 1
EAGAIN = -11
THREAD_NAMES = ("ref_main", "ref_a", "ref_b", "ref_c")
GROUPS = {
    "init": "kernel_unit_sem_k_sem_init",
    "give": "kernel_unit_sem_k_sem_give",
    "take": "kernel_unit_sem_k_sem_take",
    "resume": "kernel_unit_sem_k_sem_take",
    "flush": "kernel_unit_sem_k_sem_reset",
}
API = {"init": "z_impl_k_sem_init", "give": "z_impl_k_sem_give", "take": "z_impl_k_sem_take",
       "flush": "z_impl_k_sem_reset"}
TIMEOUTS = {"NO_WAIT": "K_NO_WAIT", "FOREVER": "K_FOREVER", "TICKS": "TEST_TIMEOUT"}


class NotConverted(Exception):
    """The behavior has a step that the harness cannot run."""


@dataclass
class Step:
    """One state of the counterexample: the step that led to it, and the state after it."""

    n: int
    actor: str
    op: str
    args: list
    timeout: str
    ret: int
    woken: list
    calls: list
    state: dict

    @property
    def k(self):
        """The number of the model step (state 1 is the initial state)."""
        return self.n - 1

    @property
    def resched(self):
        """The number of calls of z_reschedule() in this step."""
        return sum(1 for c in self.calls if c["fn"] == "z_reschedule")


def load_trace(data):
    """The steps of a counterexample (the JSON of TLC -dumpTrace json with the alias Gen)."""
    steps = []
    for n, s in data["counterexample"]["state"]:
        o = s["obs"]
        state = {k: v for k, v in s.items() if k != "obs"}
        steps.append(Step(n, o["actor"], o["op"], o["args"], o["timeout"], o["ret"], o["woken"],
                          o["calls"], state))
    return steps


def snake(probe):
    return re.sub(r"(?<!^)(?=[A-Z])", "_", probe.removeprefix("Reach_")).lower()


def cur_of(state):
    """The running thread of the one CPU, or None for the idle thread."""
    (t,) = state["cur"].values()
    return t if t in state["tstate"] else None


def model_threads(steps):
    return list(steps[0].state["tstate"])


def step_class(prev, step, threads):
    """The class of a step: a call (init give take flush resume), or for op env: timeout, abort, select."""
    if step.op != "env":
        return step.op
    p, s = prev.state, step.state
    dead = [t for t in threads if s["tstate"][t] == "dead" and p["tstate"][t] != "dead"]
    if dead:
        return "abort"
    if s["prio"] != p["prio"]:
        raise NotConverted("a priority change of the environment")
    woke = [t for t in threads if p["tstate"][t] == "pending" and s["tstate"][t] == "ready"]
    if woke:
        if len(woke) == 1 and s["swapRet"][woke[0]] == EAGAIN and len(s["tq"]) < len(p["tq"]):
            return "timeout"
        raise NotConverted("a step of the environment that is not a timeout or an abort")
    if s["tstate"] != p["tstate"] or s["tq"] != p["tq"]:
        raise NotConverted("a step of the environment that is not a timeout or an abort")
    return "select"


def dead_thread(prev, step, threads):
    """The thread that the step of the environment aborted."""
    (dead,) = [t for t in threads if step.state["tstate"][t] == "dead"
               and prev.state["tstate"][t] != "dead"]
    return dead


POLL_FN = "z_handle_obj_poll_events"


def polls(step):
    """The calls of z_handle_obj_poll_events() in a step."""
    return [c for c in step.calls if c["fn"] == POLL_FN]


def pends(step):
    """A take that waits: the model has no return value yet."""
    return step.op == "take" and step.ret == NORET


@dataclass
class Plan:
    """The result of the analysis of a behavior."""

    main: str                 # the model thread that is ref_main
    count: int                # sem_prepare(): count and limit before the first step
    limit: int
    waiters: list             # (thread, timeout) of the set-up waits, in order
    ready: list               # the ready threads in the order of their first run
    items: list = field(default_factory=list)
    skipped: int = 0          # the number of steps that the set-up replaces


@dataclass
class Item:
    """One piece of the test body."""

    kind: str                 # direct, isr, block
    step: Step
    env: list = field(default_factory=list)    # for a block: the environment items
    close: Step = None                         # for a block: the resume step (None: the behavior ends)
    completion: list = field(default_factory=list)   # for a block: the threads that the test aborts
    actor: str = ""           # for a scheduler step outside a wait: the thread that dies (abort)


@dataclass
class Env:
    kind: str                 # thread, isr, timeout, abort
    step: Step
    actor: str = ""
    carry: Step = None        # the last step without an action before this one


def prefix_length(steps, threads):
    """The steps at the start that only prepare: init and waits, and selections."""
    k = 0
    for i, s in enumerate(steps[1:], 1):
        prev = steps[i - 1]
        cls = step_class(prev, s, threads) if s.op == "env" else s.op
        if (cls == "init" and s.ret == 0) or pends(s) or cls == "select":
            k = i
        else:
            break
    return k


def analyse(steps, start, main):
    """Plan the steps after steps[start] with the thread main as ref_main."""
    threads = model_threads(steps)
    plan = Plan(main=main, count=0, limit=0, waiters=[], ready=[])
    first = steps[start]
    plan.count = first.state["count"]["s1"]
    plan.limit = first.state["limit"]["s1"]
    # The waits that the set-up replaces, in the order of their arrival.
    for s in steps[1:start + 1]:
        if pends(s):
            plan.waiters.append((s.actor, s.timeout))
    plan.skipped = start
    block = None
    carry = None
    seen_run = [main]
    for i in range(start + 1, len(steps)):
        prev, s = steps[i - 1], steps[i]
        cls = step_class(prev, s, threads)
        cur = cur_of(s.state)
        if cur is not None and cur not in seen_run:
            seen_run.append(cur)
        if cls == "select":
            carry = s
            continue
        if block is None:
            if cls == "resume":
                continue        # a waiter of the set-up returns: the test checks its return value
            if cls == "timeout":
                plan.items.append(Item("timeout", s))
                continue
            if cls == "abort":
                plan.items.append(Item("abort", s, actor=dead_thread(prev, s, threads)))
                continue
            if s.actor == main:
                if pends(s):
                    block = Item("block", s)
                    plan.items.append(block)
                    carry = s
                else:
                    plan.items.append(Item("direct", s))
            elif s.actor not in threads:
                plan.items.append(Item("isr", s))
            else:
                raise NotConverted(f"{s.actor} acts while {main} does not wait: the thread would "
                                   "preempt ref_main, and the harness has one stack")
            continue
        # Inside a wait of main.
        if cls == "resume":
            if s.actor != main:
                continue        # a waiter of the set-up returns
            block.close = s
            block = None
            carry = None
            continue
        if cls == "timeout":
            block.env.append(Env("timeout", s, carry=carry))
            carry = s
            continue
        if cls == "abort":
            block.env.append(Env("abort", s, actor=dead_thread(prev, s, threads), carry=carry))
            carry = s
            continue
        if pends(s):
            raise NotConverted(f"{s.actor} waits in k_sem_take() while {main} waits: the harness "
                               "has one stack, and it cannot run a second waiting caller")
        who = "isr" if s.actor not in threads else "thread"
        block.env.append(Env(who, s, actor=s.actor, carry=carry))
        carry = s
    if block is not None:
        # The behavior ends while main waits.
        last = steps[-1]
        if last.state["tstate"][main] == "pending":
            raise NotConverted(f"the behavior ends while {main} waits, and no step wakes it")
        if cur_of(last.state) != main:
            block.completion = [t for t in [cur_of(last.state)] + threads
                                if t != main and last.state["tstate"][t] == "ready"]
            block.completion = list(dict.fromkeys(block.completion))
    waiting = [w for w, _ in plan.waiters]
    plan.ready = [t for t in seen_run if t != main and t not in waiting]
    for t in threads:
        if t != main and t not in plan.ready and t not in waiting:
            plan.ready.append(t)
    if not plan.items:
        raise NotConverted("no call after the set-up")
    return plan


def plan_behavior(steps):
    """Plan with ref_main as the first thread that runs. Else use the set-up of the start."""
    threads = model_threads(steps)
    if len(threads) > len(THREAD_NAMES):
        raise NotConverted("more threads than the harness has")
    if len(steps[0].state["count"]) != 1:
        raise NotConverted("more than one semaphore")
    first = cur_of(steps[0].state)
    try:
        # The start: the memory of the semaphore is not initialized.
        return analyse(steps, 0, first)
    except NotConverted as err:
        k = prefix_length(steps, threads)
        main = cur_of(steps[k].state) if k else None
        if not k or main is None:
            raise NotConverted(f"{err}; as a set-up, the behavior has no step left for a test "
                               "to run") from err
        return analyse(steps, k, main)


class Emitter:
    """The C text of one test."""

    def __init__(self, probe, steps, plan):
        self.probe = probe
        self.steps = steps
        self.plan = plan
        self.sn = "gen_" + snake(probe)
        self.threads = model_threads(steps)
        names = {plan.main: "ref_main"}
        order = [t for t in plan.ready] + [t for t, _ in plan.waiters if t not in plan.ready]
        for t in self.threads:
            if t not in names and t not in order:
                order.append(t)
        free = iter(THREAD_NAMES[1:])
        for t in order:
            if t not in names:
                names[t] = next(free)
        self.names = names
        self.funcs = []
        self.nfunc = 0
        self.has_poll = any(polls(s) for s in steps)

    def cname(self, t):
        return "&" + self.names[t]

    def resched_before(self, step):
        """The number of z_reschedule() calls of the steps that run, up to and including step."""
        return sum(s.resched for s in self.steps[:step.n] if s.n > self.plan.skipped + 1)

    def asserts(self, step, indent):
        """The lines that assert the state after step."""
        st = step.state
        out = [f"zassert_equal(gen_sem.count, {st['count']['s1']}U);",
               f"zassert_equal(gen_sem.limit, {st['limit']['s1']}U);"]
        for t in self.threads:
            ts = st["tstate"][t]
            if ts == "pending":
                out.append(f"zassert_true(ref_is_pending({self.cname(t)}));")
            elif ts == "ready":
                out.append(f"zassert_true(ref_is_ready({self.cname(t)}));")
        cur = cur_of(st)
        if cur is not None:
            out.append(f"zassert_equal_ptr(_current, {self.cname(cur)});")
        out.append(f"zassert_equal(ref_reschedules(), {self.resched_before(step)}U);")
        if self.has_poll:
            n = sum(len(polls(x)) for x in self.steps[:step.n] if x.n > self.plan.skipped + 1)
            out.append(f"zassert_equal({POLL_FN}_fake.call_count, {n});")
        return [indent + x for x in out]

    def poll_setup(self, step, indent):
        """The return value of the fake of z_handle_obj_poll_events(): the model has chosen it."""
        return [f"{indent}{POLL_FN}_fake.return_val = {'true' if c['ret'] else 'false'};"
                for c in polls(step)[:1]]

    def poll_observe(self, step, indent):
        return [f"{indent}zassert_equal({POLL_FN}_fake.arg1_val, {c['arg']});"
                for c in polls(step)[-1:]]

    def observe(self, step, indent):
        """The lines after the call of step: the woken threads and their return values."""
        out = []
        if step.op in ("give", "flush"):
            names = ", ".join(self.cname(t) for t in step.woken)
            if step.woken:
                out.append(f"struct k_thread *expect{step.k}[] = {{{names}}};")
                out.append(f"gen_assert_woken(n0, expect{step.k}, ARRAY_SIZE(expect{step.k}));")
            else:
                out.append("gen_assert_woken(n0, NULL, 0);")
            for t in step.woken:
                out.append(f"zassert_equal(ref_ret({self.cname(t)}), {c_value(step.state['swapRet'][t])});")
        return [indent + x for x in out]

    def call(self, step):
        """The C call of a step."""
        if step.op == "init":
            c, lim = step.args
            text = f"{API['init']}(&gen_sem, {c}U, {lim}U)"
        elif step.op == "take":
            text = f"{API['take']}(&gen_sem, {TIMEOUTS[step.timeout]})"
        else:
            text = f"{API[step.op]}(&gen_sem)"
        if step.op in ("init", "take") and step.ret != NORET:
            return f"zassert_equal({text}, {c_value(step.ret)});"
        return text + ";"

    def env_function(self, env):
        """A function for an environment step that is a call. Returns its name."""
        s = env.step
        self.nfunc += 1
        name = f"{self.sn}_s{s.k}"
        body = []
        if s.op in ("give", "flush"):
            body.append("unsigned int n0 = n_woken;")
            body.append("")
        body.append(f"/* step {s.k}: {describe(s)} */")
        if env.carry is not None:
            body.append("/* The state before the step (the state after step "
                        f"{env.carry.k}). */")
            body += self.asserts(env.carry, "")
        body.append("")
        body += self.poll_setup(s, "")
        body.append(self.call(s))
        body += self.poll_observe(s, "")
        body += self.observe(s, "")
        body += self.asserts(s, "")
        self.funcs.append(f"static void {name}(void)\n{{\n"
                          + "\n".join(("\t" + x) if x else "" for x in body) + "\n}\n")
        return name

    def body(self):
        plan = self.plan
        steps = self.steps
        ind = "\t"
        out = []
        first = steps[0]
        if plan.skipped:
            out.append(f"{ind}sem_prepare(&gen_sem, {plan.count}U, {plan.limit}U);")
        else:
            out.append(f"{ind}sem_prepare(&gen_sem, 0U, 0U);")
        main_prio = -first.state["prio"][plan.main]
        out.append(f"{ind}ref_install({main_prio});")
        for t in plan.ready:
            out.append(f"{ind}ref_thread({self.cname(t)}, {-first.state['prio'][t]});")
        for t, to in plan.waiters:
            out.append(f"{ind}ref_thread({self.cname(t)}, {-first.state['prio'][t]});")
            out.append(f"{ind}ref_wait({self.cname(t)}, &gen_sem, {TIMEOUTS[to]});")
        out.append(f"{ind}env_sem = &gen_sem;")
        for it in plan.items:
            out.append("")
            if it.kind in ("timeout", "abort"):
                out.append(f"{ind}/* step {it.step.k}: {describe(it.step, it.kind)} */")
                if it.kind == "timeout":
                    out.append(f"{ind}gen_timeout();")
                else:
                    out.append(f"{ind}gen_abort({self.cname(it.actor)});")
                out += self.asserts(it.step, ind)
            elif it.kind == "direct":
                out.append(f"{ind}/* step {it.step.k}: {describe(it.step)} */")
                out.append(f"{ind}n0 = n_woken;")
                out += self.poll_setup(it.step, ind)
                out.append(ind + self.call(it.step))
                out += self.poll_observe(it.step, ind)
                out += self.observe(it.step, ind)
                out += self.asserts(it.step, ind)
            elif it.kind == "isr":
                name = self.env_function(Env("isr", it.step, actor=it.step.actor))
                out.append(f"{ind}/* step {it.step.k}: {describe(it.step)} */")
                out.append(f"{ind}gen_run_isr({name});")
            else:
                out += self.block(it)
        out.append("")
        out.append(f"{ind}ref_assert_ok();")
        return "\n".join(out)

    def block(self, it):
        ind = "\t"
        out = [f"{ind}/* step {it.step.k}: {describe(it.step)} */"]
        for e in it.env:
            if e.kind in ("thread", "isr"):
                name = self.env_function(e)
                fn = "ref_env_thread" if e.kind == "thread" else "ref_env_isr"
                args = f"{self.cname(e.actor)}, {name}" if e.kind == "thread" else name
                out.append(f"{ind}{fn}({args});")
            elif e.kind == "timeout":
                out.append(f"{ind}gen_env_timeout();")
            else:
                out.append(f"{ind}gen_env_abort({self.cname(e.actor)});")
        for t in it.completion:
            out.append(f"{ind}gen_env_abort({self.cname(t)});  /* completion: not a step of the model */")
        if it.close is not None:
            ret, final = it.close.ret, it.close
        else:
            final = self.steps[-1]
            ret = final.state["swapRet"][self.plan.main]
        to = TIMEOUTS[it.step.timeout]
        out.append(f"{ind}zassert_equal({API['take']}(&gen_sem, {to}), {c_value(ret)});")
        if it.close is not None:
            out += self.asserts(final, ind)
        else:
            out.append(f"{ind}zassert_equal_ptr(_current, &ref_main);")
            out.append(f"{ind}zassert_equal(gen_sem.count, {final.state['count']['s1']}U);")
        return out


def c_value(v):
    """A return value as C text: the error names of the model."""
    return {EAGAIN: "-EAGAIN", -16: "-EBUSY", -22: "-EINVAL"}.get(v, str(v))


def describe(s, kind="env"):
    """A short text of a step for a comment."""
    if s.op == "env":
        return {"timeout": "a timeout expires", "abort": "a thread is aborted"}.get(kind, "the environment")
    if s.op == "resume":
        return f"{s.actor} returns from k_sem_take() with {s.ret}"
    a = {"init": f"k_sem_init({s.args[0]}, {s.args[1]})" if s.args else "k_sem_init()",
         "give": "k_sem_give()", "take": f"k_sem_take({s.timeout})", "flush": "k_sem_reset()"}[s.op]
    tail = "" if s.ret == NORET else f" returns {s.ret}"
    if s.woken:
        tail += " and wakes " + ", ".join(s.woken)
    return f"{s.actor} calls {a}{tail}"


def convert_probe(probe, steps):
    """The C text of the test of one probe. Raises NotConverted."""
    plan = plan_behavior(steps)
    em = Emitter(probe, steps, plan)
    body = em.body()
    last = [s for s in steps if s.op not in ("env", "none")][-1]
    group = GROUPS[last.op]
    lines = []
    desc = PROBES.get(probe, ("", probe))[1]
    lines.append("/**")
    lines.append(f" * @brief Generated from the probe {probe} of the model: {desc}.")
    lines.append(" *")
    lines.append(" * @details")
    lines.append(f" * The behavior of the model has {len(steps) - 1} steps. ref_main is the model thread "
                 f"{plan.main}.")
    if plan.skipped:
        lines.append(f" * The first {plan.skipped} steps are the set-up (sem_prepare(), ref_wait()).")
    for s in steps[1:]:
        lines.append(f" * - {s.k}. {describe(s)}")
    lines.append(" * - Expected: in each step, the return value, the woken threads, the count, the "
                 "thread states,")
    lines.append(" *   the running thread and the number of calls of z_reschedule() of the model.")
    lines.append(" *")
    lines.append(f" * @ingroup {group}")
    lines.append(" */")
    text = "\n".join(lines) + "\n"
    funcs = "\n".join(em.funcs)
    test = (f"ZTEST(sem_unit, test_gen_{snake(probe)})\n{{\n\tunsigned int n0 = n_woken;\n\n"
            f"\tARG_UNUSED(n0);\n\n{body}\n}}\n")
    conds = [GUARDS[probe]] if probe in GUARDS else []
    if any(it.completion for it in plan.items if it.kind == "block"):
        # The completion aborts the thread that runs. The model of the platform does not allow it:
        # the aborted thread would wait inside the wait of ref_main (platform.c, after_switch()).
        conds.append("!defined(CONFIG_KERNEL_UNIT_SEM_REAL_SCHED)")
    out = (funcs + "\n" if funcs else "") + text + test
    if conds:
        out = f"#if {' && '.join(conds)}\n{out}#endif\n"
    return out


PREAMBLE = r"""/*
 * Copyright (c) 2026 inovex GmbH
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * GENERATED FILE. Do not edit.
 *
 * Unit tests of k_sem from the behaviors of the model KSem (spec/tla/kernel/KSem.tla):
 * the shortest counterexamples of the reachability probes of spec/tla/verification/mc/kernel/sem/MCKSemReach.tla.
 *
 * Model revision: {rev}
 * TLC: {tlc}
 * Recorded behaviors: tests/kernel/unit/sem/gen/<probe>.json
 * Command: {cmd}
 * The behaviors come from: TLA2TOOLS=<tla2tools.jar> scripts/tla/gen_ksem_tests.py record
 *
 * This file is part of test_sem.c (#include in the scenarios with
 * CONFIG_KERNEL_UNIT_SEM_GEN). It uses the helpers ref_*() of test_sem.c.
 *
 * Probes not converted:
{skipped}
 */

/* The semaphore of the generated tests. */
static struct k_sem gen_sem;

/* The environment steps of the harness, on the reference fake and on the real scheduler. */
#ifdef CONFIG_KERNEL_UNIT_SEM_REAL_SCHED
static void __maybe_unused gen_env_timeout(void) { kernel_unit_contract_env_timeout(); }
static void __maybe_unused gen_env_abort(struct k_thread *t) { kernel_unit_contract_env_abort(t); }
static void __maybe_unused gen_run_isr(void (*action)(void)) { kernel_unit_contract_run_isr(action); }
static void __maybe_unused gen_timeout(void) { kernel_unit_contract_timeout(); }
static void __maybe_unused gen_abort(struct k_thread *t) { kernel_unit_contract_abort(t); }
#else
static void __maybe_unused gen_env_timeout(void) { kernel_unit_sched_ref_env_timeout(); }
static void __maybe_unused gen_env_abort(struct k_thread *t) { kernel_unit_sched_ref_env_abort(t); }
static void __maybe_unused gen_run_isr(void (*action)(void)) { kernel_unit_sched_ref_run_isr(action); }
static void __maybe_unused gen_timeout(void) { kernel_unit_sched_ref_timeout(); }
static void __maybe_unused gen_abort(struct k_thread *t) { kernel_unit_sched_ref_abort(t); }
#endif

/* The threads that the wakes since n0 selected are the expected threads, in any order. */
static void gen_assert_woken(unsigned int n0, struct k_thread **expect, size_t n)
{
	zassert_equal(n_woken - n0, n);
	for (size_t i = 0; i < n; i++) {
		bool hit = false;

		for (size_t j = n0; j < n_woken; j++) {
			hit = hit || (woken[j] == expect[i]);
		}
		zassert_true(hit);
	}
}
"""


def git(*args):
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True,
                          check=False).stdout.strip()


def model_revision():
    """The last commit that changed the model, the probes or their configurations (not the alias)."""
    paths = [*(f"spec/tla/kernel/{m}.tla" for m in ("KSem", "Waitable", "Scheduler", "WaitQueue", "Timeout")),
             "spec/tla/lib", "spec/tla/arch", "spec/tla/verification/mc/kernel/sem/MCKSem.tla",
             "spec/tla/verification/mc/kernel/sem/MCKSemReach.tla",
             "spec/tla/verification/mc/kernel/sem/configs/MCKSemReach_default.cfg",
             "spec/tla/verification/mc/kernel/sem/configs/MCKSemReach_poll.cfg"]
    return git("log", "-1", "--format=%h %s", "--", *paths) or "unknown"


def tlc_identity():
    want = (TOOLS / "tla2tools.sha256").read_text().split()[0]
    return f"tla2tools.jar sha256 {want[:12]}"


def read_traces(directory):
    out = {}
    for probe in PROBES:
        f = directory / f"{probe}.json"
        if f.exists():
            out[probe] = load_trace(json.loads(f.read_text()))
    return out


def generate(traces, rev, tlc, cmd):
    """The text of the C file and the list of the results: (probe, None | reason)."""
    parts, results = [], []
    for probe, steps in traces.items():
        try:
            parts.append(convert_probe(probe, steps))
            results.append((probe, None))
        except NotConverted as err:
            results.append((probe, str(err)))
    skipped = "\n".join(
        textwrap.fill(f"- {p}: {r}", width=96, initial_indent=" * ", subsequent_indent=" *   ")
        for p, r in results if r) or " * - none"
    text = PREAMBLE
    for key, value in (("{rev}", rev), ("{tlc}", tlc), ("{cmd}", cmd),
                       ("{skipped}", skipped.replace("*/", "* /"))):
        text = text.replace(key, value)
    text += "\n" + "\n".join(parts)
    return text, results


def probe_config(probe):
    """The text of the .cfg file of one probe run: the base configuration of the probe, with
    the one probe as the invariant, and the alias Gen."""
    base, _ = PROBES[probe]
    cfg = (MC / "configs" / base).read_text().split("\nINVARIANTS", 1)[0]
    return f"{cfg}\nINVARIANTS\n    {probe}\nALIAS Gen\n"


def run_tlc(probe, out_json, jar, heap="4g"):
    """Run TLC on verification/mc/kernel/sem/MCKSemGen.tla for one probe. Writes the counterexample as JSON."""
    want = (TOOLS / "tla2tools.sha256").read_text().split()[0]
    have = hashlib.sha256(Path(jar).read_bytes()).hexdigest()
    if have != want:
        raise SystemExit(f"gen_ksem_tests: {jar} has the hash {have}, expected {want}")
    with tempfile.TemporaryDirectory(prefix="gen_ksem_") as tmp:
        cfg_file = Path(tmp) / f"{probe}.cfg"
        cfg_file.write_text(probe_config(probe))
        cmd = ["java", "-XX:+UseParallelGC", f"-Xmx{heap}", f"-Djava.io.tmpdir={tmp}",
               f"-DTLA-Library={SPEC / 'lib'}:{SPEC / 'arch' / 'arm'}:{SPEC / 'kernel'}",
               "-cp", str(jar), "tlc2.TLC", "-workers", "1", "-fp", "0", "-cleanup",
               "-noGenerateSpecTE", "-metadir", str(Path(tmp) / "states"),
               "-dumpTrace", "json", str(out_json), "-config", str(cfg_file), "MCKSemGen.tla"]
        res = subprocess.run(cmd, cwd=MC, capture_output=True, text=True, check=False)
    if f"Invariant {probe} is violated" not in res.stdout:
        raise SystemExit(f"gen_ksem_tests: TLC found no behavior for {probe}:\n{res.stdout[-2000:]}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    rec = sub.add_parser("record", help="run TLC and write the behaviors")
    rec.add_argument("probes", nargs="*")
    rec.add_argument("--traces", type=Path, default=TRACES)
    rec.add_argument("--heap", default="4g")
    conv = sub.add_parser("convert", help="write the C file from the recorded behaviors")
    conv.add_argument("-o", "--output", type=Path, default=DEFAULT_OUT)
    conv.add_argument("--traces", type=Path, default=TRACES)
    conv.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)

    if args.cmd == "record":
        jar = os.environ.get("TLA2TOOLS")
        if not jar:
            raise SystemExit("gen_ksem_tests: set TLA2TOOLS to the path of tla2tools.jar")
        args.traces.mkdir(parents=True, exist_ok=True)
        for probe in args.probes or PROBES:
            if probe not in PROBES:
                raise SystemExit(f"gen_ksem_tests: unknown probe {probe}")
            run_tlc(probe, args.traces / f"{probe}.json", jar, args.heap)
            print(f"recorded {probe}")
        return 0

    traces = read_traces(args.traces)
    text, results = generate(traces, model_revision(), tlc_identity(), f"{TOOL_NAME} convert")
    for probe, reason in results:
        print(f"{probe}: " + ("converted" if reason is None else f"not converted: {reason}"))
    if args.check:
        same = args.output.exists() and args.output.read_text() == text
        print("up to date" if same else f"{args.output} differs from the recorded behaviors")
        return 0 if same else 1
    args.output.write_text(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
