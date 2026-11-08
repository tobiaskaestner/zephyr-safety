# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The generator of unit tests from the behaviors of KSem (scripts/tla/gen_ksem_tests.py).

The tests build small behaviors in the form of the TLC output (the alias Gen of mc/kernel/sem/MCKSemGen.tla) and check
the analysis and the C text. One test checks that the committed C file is the output of the recorded behaviors.
TLC never runs."""

import importlib.util
import json
from pathlib import Path

import pytest

from probatrix.core import config

REPO = config.project().repo
TOOL = REPO / "scripts/tla/gen_ksem_tests.py"
INC = REPO / "tests/kernel/unit/sem/src/test_sem_gen.inc"


@pytest.fixture(scope="module")
def gen():
    s = importlib.util.spec_from_file_location("gen_ksem_tests_under_test", TOOL)
    mod = importlib.util.module_from_spec(s)
    s.loader.exec_module(mod)
    return mod


def state(cur, ts, count=0, limit=2, swap=None, tq=(), prio=None):
    """The part of the alias Gen without obs, for the threads t1, t2, t3."""
    threads = ["t1", "t2", "t3"]
    return {
        "count": {"s1": count}, "limit": {"s1": limit}, "init": {"s1": True},
        "cur": {"c1": cur},
        "tstate": dict(zip(threads, ts)),
        "prio": prio or {t: -1 for t in threads},
        "pendedOn": {t: "NoObj" for t in threads},
        "swapRet": swap or {t: 1 for t in threads},
        "tq": list(tq),
    }


def obs(actor="IdleT", op="none", args=(), timeout="none", ret=1, woken=(), calls=()):
    return {"actor": actor, "op": op, "woken": list(woken), "ret": ret,
            "calls": [{"fn": fn, "obj": "s1", "ret": r, "arg": a, "res": 0, "thread": "IdleT"} for fn, a, r in calls],
            "args": list(args), "obj": "s1", "timeout": timeout}


def trace(*steps):
    """steps: (obs, state). The first one is the initial state."""
    return {"vars": [], "counterexample": {"action": [], "state": [
        [i + 1, {"obs": o, **s}] for i, (o, s) in enumerate(steps)]}}


R3 = ("ready",) * 3
INIT = (obs(), state("t1", R3, limit=0))
INIT_OP = (obs("t1", "init", (0, 2), ret=0, calls=[("z_waitq_init", 0, 0)]), state("t1", R3))
PEND = (obs("t1", "take", timeout="FOREVER", calls=[("z_pend_curr", -1, 0)]),
        state("t2", ("pending", "ready", "ready"), swap={"t1": -11, "t2": 1, "t3": 1}))
GIVE_T2 = (obs("t2", "give", woken=["t1"], calls=[("z_sched_wake", 0, 1), ("z_reschedule", 0, 0)]),
           state("t2", R3, swap={"t1": 0, "t2": 1, "t3": 1}))


def load(gen, *steps):
    return gen.load_trace(trace(*steps))


def test_the_steps_have_the_fields_of_the_observation(gen):
    steps = load(gen, INIT, INIT_OP, PEND, GIVE_T2)
    assert [s.op for s in steps] == ["none", "init", "take", "give"]
    assert steps[3].woken == ["t1"] and steps[3].resched == 1 and steps[3].k == 3
    assert steps[2].timeout == "FOREVER" and gen.pends(steps[2])


def test_a_call_of_the_running_thread_is_a_direct_call(gen):
    give = (obs("t1", "give", calls=[("z_sched_wake", 0, 0)]), state("t1", R3, count=1))
    plan = gen.plan_behavior(load(gen, INIT, INIT_OP, give))
    assert plan.main == "t1" and plan.skipped == 0
    assert [i.kind for i in plan.items] == ["direct", "direct"]


def test_a_call_of_another_thread_in_the_wait_is_an_environment_step(gen):
    steps = load(gen, INIT, INIT_OP, PEND, GIVE_T2)
    plan = gen.plan_behavior(steps)
    block = plan.items[-1]
    assert block.kind == "block" and block.close is None
    assert [(e.kind, e.actor) for e in block.env] == [("thread", "t2")]
    # The woken thread is ready, and another thread runs: the test ends the wait with an abort.
    assert block.completion == ["t2", "t3"]
    text = gen.convert_probe("Reach_X", steps)
    assert "ref_env_thread(&ref_a, gen_x_s3);" in text
    assert "gen_env_abort(&ref_a);" in text
    assert "zassert_equal(z_impl_k_sem_take(&gen_sem, K_FOREVER), 0);" in text
    assert "!defined(CONFIG_KERNEL_UNIT_SEM_REAL_SCHED)" in text    # the completion needs the fake


def test_the_woken_thread_that_runs_needs_no_completion(gen):
    give = (obs("t2", "give", woken=["t1"], calls=[("z_sched_wake", 0, 1), ("z_reschedule", 0, 0)]),
            state("t1", R3, swap={"t1": 0, "t2": 1, "t3": 1}))
    plan = gen.plan_behavior(load(gen, INIT, INIT_OP, PEND, give))
    assert plan.items[-1].completion == []


def test_a_timeout_is_a_scheduler_step(gen):
    timed = (obs("t1", "take", timeout="TICKS", calls=[("z_pend_curr", 1, 0)]),
             state("t2", ("pending", "ready", "ready"), swap={"t1": -11, "t2": 1, "t3": 1}, tq=["t1"]))
    expiry = (obs(op="env"), state("t1", R3, swap={"t1": -11, "t2": 1, "t3": 1}))
    resume = (obs("t1", "resume", ret=-11, calls=[]), state("t1", R3))
    steps = load(gen, INIT, INIT_OP, timed, expiry, resume)
    assert gen.step_class(steps[2], steps[3], gen.model_threads(steps)) == "timeout"
    plan = gen.plan_behavior(steps)
    block = plan.items[-1]
    assert [e.kind for e in block.env] == [("timeout")] and block.close.ret == -11
    text = gen.convert_probe("Reach_X", steps)
    assert "gen_env_timeout();" in text
    assert "zassert_equal(z_impl_k_sem_take(&gen_sem, TEST_TIMEOUT), -EAGAIN);" in text


def test_a_selection_of_the_scheduler_needs_no_step(gen):
    steps = load(gen, INIT, INIT_OP,
                 (obs(op="env"), state("t2", R3)))
    assert gen.step_class(steps[1], steps[2], gen.model_threads(steps)) == "select"


def test_an_abort_is_a_scheduler_step(gen):
    steps = load(gen, INIT, (obs(op="env"), state("t1", ("ready", "dead", "ready"))))
    assert gen.step_class(steps[0], steps[1], gen.model_threads(steps)) == "abort"
    assert gen.dead_thread(steps[0], steps[1], gen.model_threads(steps)) == "t2"


def test_a_priority_change_is_not_converted(gen):
    steps = load(gen, INIT, (obs(op="env"), state("t1", R3, prio={"t1": 0, "t2": -1, "t3": -1})))
    with pytest.raises(gen.NotConverted, match="priority"):
        gen.step_class(steps[0], steps[1], gen.model_threads(steps))


def test_a_second_waiting_caller_makes_the_start_a_set_up(gen):
    wait2 = (obs("t2", "take", timeout="FOREVER", calls=[("z_pend_curr", -1, 0)]),
             state("t3", ("pending", "pending", "ready"), swap={"t1": -11, "t2": -11, "t3": 1}))
    reset = (obs("t3", "flush", woken=["t1", "t2"],
                 calls=[("z_sched_wake", -11, 1), ("z_sched_wake", -11, 1), ("z_reschedule", 0, 0)]),
             state("t3", R3, swap={"t1": -11, "t2": -11, "t3": 1}))
    steps = load(gen, INIT, INIT_OP, PEND, wait2, reset)
    plan = gen.plan_behavior(steps)
    assert plan.main == "t3" and plan.skipped == 3
    assert plan.waiters == [("t1", "FOREVER"), ("t2", "FOREVER")]
    text = gen.convert_probe("Reach_X", steps)
    assert "sem_prepare(&gen_sem, 0U, 2U);" in text
    assert text.count("ref_wait(&ref_") == 2
    assert "z_impl_k_sem_reset(&gen_sem);" in text
    assert "gen_assert_woken(n0, expect4, ARRAY_SIZE(expect4));" in text


def test_a_behavior_with_only_waits_is_not_converted(gen):
    wait2 = (obs("t2", "take", timeout="FOREVER", calls=[("z_pend_curr", -1, 0)]),
             state("t3", ("pending", "pending", "ready"), swap={"t1": -11, "t2": -11, "t3": 1}))
    wait3 = (obs("t3", "take", timeout="FOREVER", calls=[("z_pend_curr", -1, 0)]),
             state("IdleT", ("pending",) * 3, swap={t: -11 for t in ("t1", "t2", "t3")}))
    with pytest.raises(gen.NotConverted, match="second waiting caller"):
        gen.plan_behavior(load(gen, INIT, INIT_OP, PEND, wait2, wait3))


def test_a_thread_that_runs_while_the_main_thread_does_not_wait_is_not_converted(gen):
    other = (obs("t2", "give", calls=[("z_sched_wake", 0, 0)]), state("t1", R3, count=1))
    with pytest.raises(gen.NotConverted, match="does not wait"):
        gen.plan_behavior(load(gen, INIT, INIT_OP, other))


def test_the_end_in_a_wait_is_not_converted(gen):
    steps = load(gen, INIT, INIT_OP, PEND,
                 (obs("t2", "give", calls=[("z_sched_wake", 0, 0)]),
                  state("t2", ("pending", "ready", "ready"), count=1, swap={"t1": -11, "t2": 1, "t3": 1})))
    with pytest.raises(gen.NotConverted, match="no step wakes"):
        gen.analyse(steps, 0, "t1")
    # The tool then tries the set-up: t1 waits in the past, and t2 gives.
    assert gen.plan_behavior(steps).main == "t2"


def test_an_isr_outside_a_wait_runs_as_an_isr(gen):
    isr = (obs("i1", "take", timeout="NO_WAIT", ret=-16, calls=[("arch_irq_unlock", 0, 0)]), state("t1", R3))
    steps = load(gen, INIT, INIT_OP, isr)
    plan = gen.plan_behavior(steps)
    assert plan.items[-1].kind == "isr"
    text = gen.convert_probe("Reach_X", steps)
    assert "gen_run_isr(gen_x_s2);" in text
    assert "zassert_equal(z_impl_k_sem_take(&gen_sem, K_NO_WAIT), -EBUSY);" in text


def test_the_poll_call_of_the_model_sets_the_fake(gen):
    give = (obs("t1", "give", calls=[("z_sched_wake", 0, 0), ("z_handle_obj_poll_events", 2, 1),
                                     ("z_reschedule", 0, 0)]), state("t1", R3, count=1))
    text = gen.convert_probe("Reach_PollResched", load(gen, INIT, INIT_OP, give))
    assert "z_handle_obj_poll_events_fake.return_val = true;" in text
    assert "z_handle_obj_poll_events_fake.arg1_val, 2" in text
    assert "defined(CONFIG_POLL)" in text and "zassert_equal(ref_reschedules(), 1U);" in text


def test_the_thread_names_follow_the_first_run(gen):
    steps = load(gen, INIT, INIT_OP, PEND, GIVE_T2)
    em = gen.Emitter("Reach_X", steps, gen.plan_behavior(steps))
    assert em.names == {"t1": "ref_main", "t2": "ref_a", "t3": "ref_b"}


def test_the_priority_of_the_model_is_the_negative_priority_of_the_harness(gen):
    prio = {"t1": 0, "t2": -1, "t3": -1}
    init = (obs(), state("t1", R3, limit=0, prio=prio))
    text = gen.convert_probe("Reach_X", load(gen, init, INIT_OP, (
        obs("t1", "give", calls=[("z_sched_wake", 0, 0)]), state("t1", R3, count=1, prio=prio))))
    assert "ref_install(0);" in text and "ref_thread(&ref_a, 1);" in text


def test_the_error_names_are_those_of_the_harness(gen):
    assert [gen.c_value(v) for v in (-11, -16, -22, 0)] == ["-EAGAIN", "-EBUSY", "-EINVAL", "0"]


def test_the_probe_run_has_the_alias_and_one_probe(gen):
    cfg = gen.probe_config("Reach_PollResched")
    assert cfg.rstrip().endswith("INVARIANTS\n    Reach_PollResched\nALIAS Gen")
    assert "MCPoll = TRUE" in cfg
    assert "Reach_ReturnOk" not in gen.probe_config("Reach_GiveAtLimit")


def test_each_probe_has_a_recorded_behavior_and_a_result(gen):
    traces = gen.read_traces(gen.TRACES)
    assert set(traces) == set(gen.PROBES)
    _, results = gen.generate(traces, "r", "t", "c")
    reasons = dict(results)
    assert reasons["Reach_AllThreadsWait"] and "second waiting caller" in reasons["Reach_AllThreadsWait"]
    assert [p for p, r in results if r is None]


def test_the_committed_file_is_the_output_of_the_recorded_behaviors(gen):
    text = INC.read_text()
    rev = next(line.split(": ", 1)[1] for line in text.splitlines() if line.startswith(" * Model revision: "))
    tlc = next(line.split(": ", 1)[1] for line in text.splitlines() if line.startswith(" * TLC: "))
    out, _ = gen.generate(gen.read_traces(gen.TRACES), rev, tlc, f"{gen.TOOL_NAME} convert")
    assert out == text


def test_the_recorded_behaviors_are_json_of_tlc(gen):
    for f in sorted(Path(gen.TRACES).glob("*.json")):
        data = json.loads(f.read_text())
        assert data["counterexample"]["state"][0][1]["obs"]["op"] == "none"
