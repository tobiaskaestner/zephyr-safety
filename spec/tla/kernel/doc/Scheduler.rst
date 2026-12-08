..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

Scheduler: the scheduler contract
=================================

.. contents:: On this page
   :local:
   :depth: 2

Scope
-----

- Role: the contract module of the scheduler API that the kernel objects
  call. It instantiates :tla:mod:`CortexM` (:tla:def:`PF <Scheduler!PF>`), :tla:mod:`WaitQueue` (:tla:def:`WQ <Scheduler!WQ>`) and
  :tla:mod:`Timeout` (:tla:def:`TO <Scheduler!TO>`). The object modules use it through the template
  :tla:mod:`Waitable`.
- C code: ``kernel/sched.c``, ``kernel/thread.c``, ``kernel/scheduler.c``, the
  internal headers ``kernel/include/ksched.h``, ``run_q.h``, ``wait_q.h``,
  ``timeout_q.h``, ``kthread.h`` and ``scheduler.h``, ``include/zephyr/irq.h``,
  ``include/zephyr/spinlock.h`` and ``arch/arm/core/cortex_m/swap_helper.S``.

Design
------

One operator for each C function of the scheduler API that the objects
call. An object action composes these operators inside one critical
section: first the changes of the wait queues and of the thread states,
then the end of the critical section (:tla:def:`Release <Scheduler!Release>`). The trace hook of the
unit tests logs one record for each call of this API. Thus the names in
the trace and in the model are the same. ``a`` is the actor (a thread or
an ISR), ``o`` an object.

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Operator
     - C function and meaning
   * - :tla:def:`PendCurr(a, o, to) <Scheduler!PendCurr>`
     - ``z_pend_curr()``: panic if ``a`` is an ISR. Else add ``a`` to the
       wait queue of ``o``, preset ``swapRet[a]`` to ``-EAGAIN``, add a
       timeout entry if ``to`` is finite (panic on a full heap), and
       switch (:tla:def:`Release(a, "swap") <Scheduler!Release>`). The swap data does not change.
   * - :tla:def:`SetSwapData(a, d) <Scheduler!SetSwapData>`
     - The thread ``a`` writes ``d`` to its swap data before a wait (msgq
       and mailbox). No step resets the swap data: the code never does.
       The swap data belongs to a later contract ``ThreadState``.
   * - :tla:def:`WakeFirst(o, ret, data) <Scheduler!WakeFirst>`
     - ``z_sched_wake()``: the best waiter leaves the wait queue, its
       timeout is cancelled, it gets ``ret`` and ``data``, it is ready.
       Not enabled if the wait queue is empty (:tla:def:`HasWaiters(o) <Scheduler!HasWaiters>` is the
       return value).
   * - :tla:def:`WakeFirstWith(o, F) <Scheduler!WakeFirstWith>`
     - ``z_unpend_first_thread_locked()`` and ``z_sched_ready_locked()``
       with object code between them (msgq copy, mutex owner). ``F(t)``
       gives the pair ``<<ret, data>>`` for the woken thread.
   * - :tla:def:`WakeAll(o, ret, data) <Scheduler!WakeAll>`
     - The loop ``while (z_sched_wake(...))``. One wake of all waiters,
       also enabled on an empty wait queue (no change).
   * - :tla:def:`UnpendAll(o) <Scheduler!UnpendAll>`
     - ``z_unpend_all()`` (``k_heap_free()``): each waiter leaves the wait
       queue with its timeout cancelled, and keeps the ``-EAGAIN`` preset
       and its old swap data. :tla:def:`HasWaiters(o) <Scheduler!HasWaiters>` before the step is the
       return value.
   * - :tla:def:`WakeWalk(o, P, Stop, D) <Scheduler!WakeWalk>`
     - ``z_sched_waitq_walk()`` with ``walk_func`` and ``post_func`` in
       one critical section: the walk visits the waiters in wait queue
       order and stops after the first waiter with ``Stop(t)``
       (:tla:def:`WaitQueue!Walked`, :tla:def:`WaitQueue!WalkStop`). Each visited waiter
       with ``P(t)`` is woken with the return value 0 and the data
       ``D(t)``. Events: ``Stop`` is false. Mailbox send: ``P`` and
       ``Stop`` are the match.
   * - :tla:def:`WakeLocked(S, ret, dat) <Scheduler!WakeLocked>`, :tla:def:`WakeThreadLocked(t, ret, d) <Scheduler!WakeThreadLocked>`
     - ``z_sched_wake_thread_locked()``: a dead (or aborting) thread is
       ignored, each other thread leaves its wait queue and is ready. The
       precondition :tla:def:`WakePre(S) <Scheduler!WakePre>`: the caller has cancelled the timeouts.
       The operator does not change the timeout queue.
   * - :tla:def:`WakeSet(S, ret, dat) <Scheduler!WakeSet>`
     - The common part of the wakes: the cancellation of the timeouts,
       then :tla:def:`WakeLocked <Scheduler!WakeLocked>`.
   * - :tla:def:`WaitqInit(o) <Scheduler!WaitqInit>`
     - ``z_waitq_init()`` from the init function of an object. On a wait
       queue with waiters the code has undefined behavior: ``panic``
       becomes ``"undefined"`` and the model stops (fault model, Kconfig
       kind 5, invariant :tla:def:`NoUndefined <Scheduler!NoUndefined>`, finding P6-u).
   * - :tla:def:`WaitQueue!Head(o) <WaitQueue!Head>`
     - The query ``z_waitq_head()`` and ``z_waitq_head_locked()``: the
       best waiter, or ``Idle`` (``WaitQueue!NoThread``).
   * - :tla:def:`PrioSet(t, p) <Scheduler!PrioSet>`
     - ``z_thread_prio_set()``: a waiter goes to the end of the waiters
       with its new priority. A ready thread (on one CPU also the current
       thread) goes to the end of the run queue for its new priority, also
       if the priority does not change, and ``update_cache(1)`` follows.
       No reschedule.
   * - :tla:def:`Release(a, kind) <Scheduler!Release>`
     - The end of the critical section. ``"unlock"``:
       ``k_spin_unlock()``, a thread keeps its CPU. ``"resched"``:
       ``z_reschedule()``, a reschedule point only if :tla:def:`ReschedOk <Scheduler!ReschedOk>` (the
       rule ``resched()``: the key of the critical section is unlocked and
       the actor is not an ISR). ``"swap"``: ``z_swap()``. For an ISR each
       kind is the exit of the ISR, which is a reschedule point.
   * - :tla:def:`ThreadTimeout(c) <Scheduler!ThreadTimeout>`, :tla:def:`Abort(a, t) <Scheduler!Abort>`, :tla:def:`Join(a, t, to) <Scheduler!Join>`,
       :tla:def:`SetPrio(a, t, p) <Scheduler!SetPrio>`, :tla:def:`Resume(t) <Scheduler!Resume>`, :tla:def:`Preempt(c) <Scheduler!Preempt>`, :tla:def:`PendSV(c) <Scheduler!PendSV>`,
       :tla:def:`IrqLockCall(a) <Scheduler!IrqLockCall>`, :tla:def:`IrqUnlockCall(a) <Scheduler!IrqUnlockCall>`
     - Environment actions: the expiry of the first timeout on CPU ``c``,
       ``k_thread_abort()`` (with the static ``unpend_all()`` of the join
       queue), ``k_thread_join()``, ``k_thread_priority_set()``, the return
       from the swap, an interrupt or IPI that selects a thread on ``c``,
       the PendSV handler (``arch_swap()`` only), ``irq_lock()`` and
       ``irq_unlock()`` of a thread outside a kernel call.

**The selection rule.** At each reschedule point, CPU ``c`` selects a thread
from :tla:def:`Choices(c, ...) <Scheduler!Choices>`. On one CPU this is the cache of the code
(:tla:def:`CacheOf <Scheduler!CacheOf>`). With ``arch_swap()`` the reschedule point only sets PendSV
pending, and the step :tla:def:`PendSV <Scheduler!PendSV>` selects the cache as it is then
(:tla:mod:`CortexM`). ``next_up()`` gives the head of the run queue: the highest
priority, then the position (``rqStamp``). The current thread stays in the run
queue, so "the current thread wins a tie" is only a result of its position.
``should_preempt()`` accepts the head if the flag ``preemptOk`` (the argument
of the last ``update_cache()``) is true, if the current thread cannot run, or
if it is preemptible. Else the current thread keeps the CPU (the cooperative
rule). A wake and a timeout call ``update_cache(0)``. A wait,
``z_thread_prio_set()`` of a ready thread and an abort call
``update_cache(1)``: then the next reschedule point has no cooperative rule.
Threads that become ready in one critical section get any order among them (no
document orders them). On SMP the rule is :tla:def:`SmpChoices <Scheduler!SmpChoices>` (design exploration):
a ready cooperative thread keeps the CPU, the current thread wins a tie, else
any thread with the highest priority.
``verification/mc/kernel/scheduler/MCSchedulerTest`` fixes the rules for
single states.

**The composition rule.** A critical section that changes the cache ends
with ``"resched"`` (or is an ISR). Then on one CPU the invariant
:tla:def:`RunRuleHolds <Scheduler!RunRuleHolds>` holds after each step: each CPU without an outer
interrupt lock and without a pending PendSV runs the thread that the rule
selects. An outer ``irq_lock()`` defers the switch of ``z_reschedule()``,
and ``irq_unlock()`` is not a reschedule point: after the unlock the
invariant fails until the next reschedule point (configuration
``p2_rule``, finding P2-w). The mutant ``missed_resched`` of
``verification/mc/kernel/scheduler/MCScheduler`` (a wake that ends with
``k_spin_unlock()``) violates it. The code itself breaks the
rule in one place: ``k_thread_abort()`` of another thread calls
``update_cache(1)`` and ends with ``k_spin_unlock()`` (configuration
``coop_rule``, finding P7-c). A mutex model that de-boosts the owner and
then ends with ``k_spin_unlock()`` must show the same. On SMP the invariant
fails until the IPI arrives (configuration ``smp_rule``, expected). The
liveness property :tla:def:`SelectionHappens <Scheduler!SelectionHappens>` holds with the fairness of
:tla:def:`Preempt <Scheduler!Preempt>`.

**Abort.** The constant ``JoinQ`` gives each thread its join queue (an
object of ``Objs``, or ``None``). :tla:def:`Abort <Scheduler!Abort>` wakes the joiners with the
return value 0 and calls ``update_cache(1)``. An abort of another thread
does not reschedule, so a joiner with a higher priority does not run until
the next reschedule point: :tla:def:`PreemptibleRunsHighest <Scheduler!PreemptibleRunsHighest>` fails
(configurations ``f14_join*``, finding F14). At coarse grain :tla:def:`Abort <Scheduler!Abort>` has no
essential threads, no ``k_thread_suspend()`` and no abort of a thread that
runs on another CPU (fine grain: the target halts itself in an IPI).

**Swap data in the models.** No step resets the swap data, so in a model each
thread keeps a value. The wakers of
``verification/mc/kernel/scheduler/MCScheduler`` give no data (``NoD``): no
guard of the scheduler reads the swap data, and with data from the wakers the
run ``small`` has more than three times the states. The data ``d1`` comes only
from :tla:def:`SetSwapData <Scheduler!SetSwapData>` (``MCExtra``: ``small_b``, ``MCSchedulerReach_b``), and
the msgq and mailbox wakes of these runs keep it.

On one CPU the module follows the run queue and the cache of
``kernel/sched.c``. The normative properties :tla:def:`PreemptibleRunsHighest <Scheduler!PreemptibleRunsHighest>`,
:tla:def:`SwitchSelectsHighest <Scheduler!SwitchSelectsHighest>`, :tla:def:`TieGoesToLongestReady <Scheduler!TieGoesToLongestReady>` and :tla:def:`CoopKeepsCpu <Scheduler!CoopKeepsCpu>`
state :need:`ZEP-SRS-2-9`, :need:`ZEP-SRS-2-12`, :need:`ZEP-SRS-2-13` and
:need:`ZEP-SRS-2-14`. TLC finds counterexamples for :tla:def:`TieGoesToLongestReady <Scheduler!TieGoesToLongestReady>`
and :tla:def:`CoopKeepsCpu <Scheduler!CoopKeepsCpu>` (expected violations): a priority change with
``k_thread_priority_set()`` and an abort with ``k_thread_abort()`` call
``update_cache(1)``. These are open design findings. They occur with both
variants of the context switch.

TLC also finds counterexamples for :tla:def:`UnlockPreempts <Scheduler!UnlockPreempts>` (:need:`ZEP-SRS-2-9`):
``irq_unlock()`` is not a reschedule point, so a thread that woke a thread
with a higher priority under an outer interrupt lock keeps the CPU after
the unlock. With ``arch_swap()``, TLC finds a counterexample for
:tla:def:`BlockedLosesCpu <Scheduler!BlockedLosesCpu>` (:need:`ZEP-SRS-2-12`, :need:`ZEP-SRS-2-14`): an ISR
that runs before PendSV can give the CPU back to a cooperative thread that
waits. These are open design findings too.

Round B (2026-10-29) added the join queue of a thread. TLC finds a
counterexample for :tla:def:`PreemptibleRunsHighest <Scheduler!PreemptibleRunsHighest>` (:need:`ZEP-SRS-2-9`):
``k_thread_abort()`` of another thread makes the joiners of the target
ready, and ``halt_thread()`` does not reschedule, so a joiner with a higher
priority does not run (finding F14). The fault-model step :tla:def:`WaitqInit <Scheduler!WaitqInit>`
models ``z_waitq_init()`` on a wait queue with waiters, which is undefined
behavior in the code; :tla:def:`NoUndefined <Scheduler!NoUndefined>` shows the path (finding P6-u).

Module Specification
--------------------

.. tla:module-body:: Scheduler
   :header: Overview
   :property-needs:

Traceability
------------

The model properties of the module, the requirements that each one
expresses and the documents that it comes from (``@source doc:``), one
table for each kind. Each property states the expected behavior. A run
that violates one is a finding of the Formal Verification Report.

Invariants
~~~~~~~~~~

.. needtable::
   :types: prop
   :filter: tla_module == "Scheduler" and kind == "invariant"
   :columns: id as "Property", expresses as "Expresses", tla_documents as "Documents"
   :colwidths: 45, 40, 15
   :style: table

Action properties
~~~~~~~~~~~~~~~~~

.. needtable::
   :types: prop
   :filter: tla_module == "Scheduler" and kind == "action-property"
   :columns: id as "Property", expresses as "Expresses", tla_documents as "Documents"
   :colwidths: 45, 40, 15
   :style: table

Liveness properties
~~~~~~~~~~~~~~~~~~~

.. needtable::
   :types: prop
   :filter: tla_module == "Scheduler" and kind == "liveness"
   :columns: id as "Property", expresses as "Expresses", tla_documents as "Documents"
   :colwidths: 45, 40, 15
   :style: table

Evidence
~~~~~~~~

The evidence is in the Formal Verification Report: model checking with TLC
(:external+formalreport:doc:`verification/mc/kernel/scheduler/README`: the
model :external+formalreport:tla:mod:`MCScheduler`, the probes
:external+formalreport:tla:mod:`MCSchedulerReach` and the example tests
:external+formalreport:tla:mod:`MCSchedulerTest`, with their runs and
results), the checks of
Apalache (:external+formalreport:doc:`verification/apalache/README`) and
the counterexamples of the findings
(:external+formalreport:doc:`counterexample-diagrams`).
