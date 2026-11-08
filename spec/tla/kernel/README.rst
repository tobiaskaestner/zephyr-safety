.. The page of the folder spec/tla/kernel in the formal design document
   (listed by spec/tla/README.rst). The document copies this file with external_content
   (doc/specification/formal-design/conf.py), as Zephyr collects the
   documentation of the boards and samples from the tree.

The kernel modules (``spec/tla/kernel``)
========================================

This folder has the modules of the kernel, with the names of the folder
``kernel/`` of Zephyr: the wait queue, the timeouts, the scheduler contract,
the template ``Waitable`` and one contract module for each kernel object.
Today the only object module is ``KSem``.

.. _tla-wait-queue:

Wait queue
----------

Zephyr orders a wait queue by priority, then by arrival:

- ``CONFIG_WAITQ_SIMPLE`` inserts a thread before the first thread with a
  lower priority (``z_priq_simple_add()``).
- ``CONFIG_WAITQ_SCALABLE`` sorts a red-black tree by priority, then by an
  ``order_key`` from a counter (``z_priq_rb_add()``).
- ``z_thread_prio_set()`` removes a waiting thread and adds it again. The
  thread then comes after the other threads with its new priority.

The model keeps the rule, not the data structure:

.. code-block:: none

   pendedOn ∈ [Threads → Objs ∪ {None}]
   stamp    ∈ [Threads → Nat]
   W(o)     ≜ {t ∈ Threads : pendedOn[t] = o}
   Before(a, b) ≜ ∨ prio[a] > prio[b]
                  ∨ prio[a] = prio[b] ∧ stamp[a] < stamp[b]
   Best(o)      ≜ CHOOSE t ∈ W(o) : ∀ u ∈ W(o) \ {t} : Before(t, u)
   Ordered(o)   ≜ the sequence of W(o), sorted by Before

``Before`` reads like the requirement text: higher priority first, then
FIFO. ``pendedOn`` is a function, so a thread waits on at most one object by
construction. The walk of ``z_sched_waitq_walk()`` is a separate
operator (``Walked``, ``WalkStop``): it follows the wait queue order with
both backends and stops at the first waiter for which ``walk_func``
returns non-zero. ``CONFIG_WAITQ_SCALABLE`` changes only what a callback
can do in the walk (no removal before the last step), not the order.
``Head(o)`` is the query ``z_waitq_head()``, with the value ``NoThread``
if no thread waits. ``WaitQueue`` does not extend ``Sequences``, so that
the name ``Head`` is free.

**Normalization.** Stamps grow without a limit, and TLC needs a finite
state space. After each step, the stamps are renumbered to their rank
(``1`` to ``|W|`` over all waiters). Two states that differ only in the
absolute stamp values become one state. A separate, bounded model can keep
real stamps with a wrap, to examine the renumbering of ``next_order_key``
in ``z_priq_rb_add()`` (an ``int``, the wrap is a signed overflow).

Higher priority means a lower number in Zephyr. ``Before`` uses the model
value ``prio`` with "greater is higher". ``Scheduler!ToZephyr`` and
``Scheduler!FromZephyr`` are the only conversion, so that the review
compares one rule.

.. tla:module:: WaitQueue
   :body:
   :property-needs:

Timeout queue
-------------

The model has no clock. A thread that waits with a finite timeout has a
timeout entry. The action ``Scheduler!ThreadTimeout(c)`` expires the first
entry of the timeout queue.
``K_FOREVER`` makes no entry. ``K_NO_WAIT`` never pends.

For a thread wait, an atomic ``ThreadTimeout`` is equal to the two-step
dispatch of ``kernel/timeout.c``: if a give wins, the handler finds nothing
to do. For the timer object this is not true (finding F1 of the paper
check). Thus ``Timeout`` offers the atomic form for coarse grain and a two-step
form for the timer model (roadmap step 4).

Bounds of time are step counters, not times:

- ``Timeout`` counts the entries that an insertion passes. The timeout list
  of ``kernel/timeout.c`` is sorted, so the cost is linear in the number of
  active timeouts. An invariant bounds the counter.
- The observation record of each action counts the work under the lock
  (wakes, walk steps). Invariants bound these counters by the number of
  waiters and the size of the resource.

These counters are the model side of the draft bound requirements
(``DRAFT-BND-*`` in the workspace notes).

A wake of more than one waiter cancels one timeout for each woken
waiter in one critical section. ``Timeout!CancelSet`` gives this cost:
``k`` removals from a queue with ``n`` entries (exact for ``DLIST``, an
upper bound for ``MINHEAP``), with the bound ``n`` times the bound of one
removal.

The liveness of a timeout needs a condition. The model has no clock, so a new
timeout can go in front of an armed timeout again and again: TLC found such a
behavior for ``TimedWaitEnds`` in the first run of
``verification/mc/kernel/scheduler/MCScheduler``. Real time permits only a
finite number of earlier deadlines (non-Zeno). Thus
``Scheduler!TimedWaitEnds`` states: if eventually no new timeout goes in front
of the timeout of ``t``, the wait of ``t`` ends.

In ``verification/mc/kernel/timeout/MCTimeout``, the invariant ``CostBounded``
holds by construction: the module computes the cost with the formula of the
backend, and the bound is a little larger. The probe ``Reach_DlistWorstCase``
(``MCTimeoutReach``)
shows that the worst case (an insertion that walks over all entries) is
reachable. The bound becomes a real check when an object action adds the costs
of several operations (for example a wake of all waiters that cancels one
timeout for each waiter).

An insertion into a full heap (``MINHEAP``) panics in ``kernel/timeout.c``.
``verification/mc/kernel/timeout/MCTimeout`` has this step (``PanicFull``) and
the invariant ``Inv_NoPanic``. This is the environment assumption "never more
armed timeouts than ``CONFIG_TIMEOUT_HEAP_MAX_ENTRIES``". The configuration
``minheap`` (capacity 3 for 3 entries) satisfies it. The configuration
``minheap_full`` (capacity 2) violates it, as expected. A model of the callers
must show that the assumption holds for a product.

.. tla:module:: Timeout
   :body:
   :property-needs:

Scheduler contract
------------------

One operator for each C function of the scheduler API that the objects
call. An object action composes these operators inside one critical
section: first the changes of the wait queues and of the thread states,
then the end of the critical section (``Release``). The trace hook of the
unit tests logs one record for each call of this API. Thus the names in
the trace and in the model are the same. ``a`` is the actor (a thread or
an ISR), ``o`` an object.

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Operator
     - C function and meaning
   * - ``PendCurr(a, o, to)``
     - ``z_pend_curr()``: panic if ``a`` is an ISR. Else add ``a`` to the
       wait queue of ``o``, preset ``swapRet[a]`` to ``-EAGAIN``, add a
       timeout entry if ``to`` is finite (panic on a full heap), and
       switch (``Release(a, "swap")``). The swap data does not change.
   * - ``SetSwapData(a, d)``
     - The thread ``a`` writes ``d`` to its swap data before a wait (msgq
       and mailbox). No step resets the swap data: the code never does.
       The swap data belongs to a later contract ``ThreadState``.
   * - ``WakeFirst(o, ret, data)``
     - ``z_sched_wake()``: the best waiter leaves the wait queue, its
       timeout is cancelled, it gets ``ret`` and ``data``, it is ready.
       Not enabled if the wait queue is empty (``HasWaiters(o)`` is the
       return value).
   * - ``WakeFirstWith(o, F)``
     - ``z_unpend_first_thread_locked()`` and ``z_sched_ready_locked()``
       with object code between them (msgq copy, mutex owner). ``F(t)``
       gives the pair ``<<ret, data>>`` for the woken thread.
   * - ``WakeAll(o, ret, data)``
     - The loop ``while (z_sched_wake(...))``. One wake of all waiters,
       also enabled on an empty wait queue (no change).
   * - ``UnpendAll(o)``
     - ``z_unpend_all()`` (``k_heap_free()``): each waiter leaves the wait
       queue with its timeout cancelled, and keeps the ``-EAGAIN`` preset
       and its old swap data. ``HasWaiters(o)`` before the step is the
       return value.
   * - ``WakeWalk(o, P, Stop, D)``
     - ``z_sched_waitq_walk()`` with ``walk_func`` and ``post_func`` in
       one critical section: the walk visits the waiters in wait queue
       order and stops after the first waiter with ``Stop(t)``
       (``WaitQueue!Walked``, ``WaitQueue!WalkStop``). Each visited waiter
       with ``P(t)`` is woken with the return value 0 and the data
       ``D(t)``. Events: ``Stop`` is false. Mailbox send: ``P`` and
       ``Stop`` are the match.
   * - ``WakeLocked(S, ret, dat)``, ``WakeThreadLocked(t, ret, d)``
     - ``z_sched_wake_thread_locked()``: a dead (or aborting) thread is
       ignored, each other thread leaves its wait queue and is ready. The
       precondition ``WakePre(S)``: the caller has cancelled the timeouts.
       The operator does not change the timeout queue.
   * - ``WakeSet(S, ret, dat)``
     - The common part of the wakes: the cancellation of the timeouts,
       then ``WakeLocked``.
   * - ``WaitqInit(o)``
     - ``z_waitq_init()`` from the init function of an object. On a wait
       queue with waiters the code has undefined behavior: ``panic``
       becomes ``"undefined"`` and the model stops (fault model, Kconfig
       kind 5, invariant ``NoUndefined``, finding P6-u).
   * - ``WaitQueue!Head(o)``
     - The query ``z_waitq_head()`` and ``z_waitq_head_locked()``: the
       best waiter, or ``Idle`` (``WaitQueue!NoThread``).
   * - ``PrioSet(t, p)``
     - ``z_thread_prio_set()``: a waiter goes to the end of the waiters
       with its new priority. A ready thread (on one CPU also the current
       thread) goes to the end of the run queue for its new priority, also
       if the priority does not change, and ``update_cache(1)`` follows.
       No reschedule.
   * - ``Release(a, kind)``
     - The end of the critical section. ``"unlock"``:
       ``k_spin_unlock()``, a thread keeps its CPU. ``"resched"``:
       ``z_reschedule()``, a reschedule point only if ``ReschedOk`` (the
       rule ``resched()``: the key of the critical section is unlocked and
       the actor is not an ISR). ``"swap"``: ``z_swap()``. For an ISR each
       kind is the exit of the ISR, which is a reschedule point.
   * - ``ThreadTimeout(c)``, ``Abort(a, t)``, ``Join(a, t, to)``,
       ``SetPrio(a, t, p)``, ``Resume(t)``, ``Preempt(c)``, ``PendSV(c)``,
       ``IrqLockCall(a)``, ``IrqUnlockCall(a)``
     - Environment actions: the expiry of the first timeout on CPU ``c``,
       ``k_thread_abort()`` (with the static ``unpend_all()`` of the join
       queue), ``k_thread_join()``, ``k_thread_priority_set()``, the return
       from the swap, an interrupt or IPI that selects a thread on ``c``,
       the PendSV handler (``arch_swap()`` only), ``irq_lock()`` and
       ``irq_unlock()`` of a thread outside a kernel call.

**The selection rule.** At each reschedule point, CPU ``c`` selects a thread
from ``Choices(c, ...)``. On one CPU this is the cache of the code
(``CacheOf``). With ``arch_swap()`` the reschedule point only sets PendSV
pending, and the step ``PendSV`` selects the cache as it is then
(``CortexM``). ``next_up()`` gives the head of the run queue: the highest
priority, then the position (``rqStamp``). The current thread stays in the run
queue, so "the current thread wins a tie" is only a result of its position.
``should_preempt()`` accepts the head if the flag ``preemptOk`` (the argument
of the last ``update_cache()``) is true, if the current thread cannot run, or
if it is preemptible. Else the current thread keeps the CPU (the cooperative
rule). A wake and a timeout call ``update_cache(0)``. A wait,
``z_thread_prio_set()`` of a ready thread and an abort call
``update_cache(1)``: then the next reschedule point has no cooperative rule.
Threads that become ready in one critical section get any order among them (no
document orders them). On SMP the rule is ``SmpChoices`` (design exploration):
a ready cooperative thread keeps the CPU, the current thread wins a tie, else
any thread with the highest priority.
``verification/mc/kernel/scheduler/MCSchedulerTest`` fixes the rules for
single states.

**The composition rule.** A critical section that changes the cache ends
with ``"resched"`` (or is an ISR). Then on one CPU the invariant
``RunRuleHolds`` holds after each step: each CPU without an outer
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
liveness property ``SelectionHappens`` holds with the fairness of
``Preempt``.

**Abort.** The constant ``JoinQ`` gives each thread its join queue (an
object of ``Objs``, or ``None``). ``Abort`` wakes the joiners with the
return value 0 and calls ``update_cache(1)``. An abort of another thread
does not reschedule, so a joiner with a higher priority does not run until
the next reschedule point: ``PreemptibleRunsHighest`` fails
(configurations ``f14_join*``, finding F14). At coarse grain ``Abort`` has no
essential threads, no ``k_thread_suspend()`` and no abort of a thread that
runs on another CPU (fine grain: the target halts itself in an IPI).

**Swap data in the models.** No step resets the swap data, so in a model each
thread keeps a value. The wakers of
``verification/mc/kernel/scheduler/MCScheduler`` give no data (``NoD``): no
guard of the scheduler reads the swap data, and with data from the wakers the
run ``small`` has more than three times the states. The data ``d1`` comes only
from ``SetSwapData`` (``MCExtra``: ``small_b``, ``MCSchedulerReach_b``), and
the msgq and mailbox wakes of these runs keep it.

On one CPU the module follows the run queue and the cache of
``kernel/sched.c``. The normative properties ``PreemptibleRunsHighest``,
``SwitchSelectsHighest``, ``TieGoesToLongestReady`` and ``CoopKeepsCpu``
state :need:`ZEP-SRS-2-9`, :need:`ZEP-SRS-2-12`, :need:`ZEP-SRS-2-13` and
:need:`ZEP-SRS-2-14`. TLC finds counterexamples for ``TieGoesToLongestReady``
and ``CoopKeepsCpu`` (expected violations): a priority change with
``k_thread_priority_set()`` and an abort with ``k_thread_abort()`` call
``update_cache(1)``. These are open design findings. They occur with both
variants of the context switch.

TLC also finds counterexamples for ``UnlockPreempts`` (:need:`ZEP-SRS-2-9`):
``irq_unlock()`` is not a reschedule point, so a thread that woke a thread
with a higher priority under an outer interrupt lock keeps the CPU after
the unlock. With ``arch_swap()``, TLC finds a counterexample for
``BlockedLosesCpu`` (:need:`ZEP-SRS-2-12`, :need:`ZEP-SRS-2-14`): an ISR
that runs before PendSV can give the CPU back to a cooperative thread that
waits. These are open design findings too.

Round B (2026-10-29) added the join queue of a thread. TLC finds a
counterexample for ``PreemptibleRunsHighest`` (:need:`ZEP-SRS-2-9`):
``k_thread_abort()`` of another thread makes the joiners of the target
ready, and ``halt_thread()`` does not reschedule, so a joiner with a higher
priority does not run (finding F14). The fault-model step ``WaitqInit``
models ``z_waitq_init()`` on a wait queue with waiters, which is undefined
behavior in the code; ``NoUndefined`` shows the path (finding P6-u).

.. tla:module:: Scheduler
   :body:
   :property-needs:

The ``Waitable`` template
-------------------------

The template has the actions ``Take``, ``Give``, ``Flush`` and
``ResumeOp``. Each object gives the template its operators. The parameters
that differ between objects are ``Avail``, ``Consume``, ``Select``,
``Deliver``, ``Settle``, ``NoWaitRet`` and ``FlushRet``. The hooks
``OnPend``, ``OnResume``, ``OnHandOver``, ``OnLeave``, ``GiveErr`` and
``Notify`` are the identity or empty for most objects.

The paper check gives this fit:

- **Instances:** sem, stack, mem_slab, queue (FIFO, LIFO).
- **Instances with an extension:** condvar (``OnPend``, ``OnResume``),
  msgq (two roles on one wait queue), events (the selection is a filter),
  mutex (priority inheritance hooks), thread join (its lock is the
  scheduler lock), timer status sync.
- **No fit:** ``k_poll``. A poller waits on several objects. It becomes a
  separate module that uses the ``Notify`` hook of the other objects.

The minimal template of the k_sem slice (``kernel/Waitable.tla``) has the
actions ``Take``, ``Give``, ``Flush``, ``ResumeOp``, ``InitOp`` and
``EnvStep`` (the step ``Scheduler!EnvNext`` in an object model, without the
return from a wait, which is the object's ``ResumeOp``). Its variables are
``r`` (the resource of each object), ``req`` (the object of the wait of
each thread, until the thread returns) and ``obs``. The other parameters of
the table below come with the objects that need them.

.. _tla-composition-pattern:

Composition pattern
~~~~~~~~~~~~~~~~~~~

The template does not declare its parameters as ``CONSTANT`` operators.
The template actions take the object operators as arguments, and the
object module calls them:

.. code-block:: none

   \* kernel/KSem.tla
   SemAvail(r, t, q)   == r.count > 0
   SemConsume(r, t, q) == <<[r EXCEPT !.count = @ - 1], OK>>
   Give(o, a) == W!Give(o, a, None, SemProduce, First, SemDeliver, SemSettle)

This is standard TLA+. TLC accepts it. Apalache also accepts operators as
arguments (it expands them), but it does not accept ``CONSTANT``
operators.

A probe confirmed this on 2026-10-21 with Apalache 0.62.4. The probe has
a template with operator arguments, a semaphore that calls it, and
``kernel/WaitQueue.tla`` below it. Apalache type-checks it and finds no error
up to 8 steps. With a planted defect in an object operator, Apalache and
TLC both report the violation. The probe gave three rules (see
:doc:`/design/apalache`): an object operator that the template calls has a type
annotation, an argument is a named operator and not a ``LAMBDA``, and a
range has constant bounds.

The observation record
~~~~~~~~~~~~~~~~~~~~~~

Each action writes the variable ``obs``. It has a generic part from the
contract (``actor``, ``op``, ``obj``, ``timeout``, ``woken``, ``ret``) and an
object part (``args``). Since the k_sem slice, the generic part has ``calls``:
the calls of the step into the lock and the scheduler contract, in order, each
as ``[fn, obj, arg, ret, res, thread]`` (``kernel/Waitable.tla``). This is the
hook-call record of the review of 2026-10-30 (answer Q3). The trace hook of
the unit tests writes the same calls from the fakes, and
``verification/trace/KSemTrace`` compares them one by one. The generated tests
can read the same record. One record type also suits Apalache.

Semaphore (``k_sem``)
---------------------

``KSem`` is the contract module of ``kernel/sem.c``, the first object of the
library. It instantiates the template module ``Waitable`` (``spec/tla/kernel``)
on the scheduler contract, at coarse grain. Its property part expresses
requirements ``ZEP-SRS-5-*``. The guards ``IsrWaits`` and ``ReInit`` are
assumptions of use. By decision D27 they move into a client module
(``clients/KSemClient.tla``), which does not exist yet.

.. tla:module:: KSem
   :body:
   :property-needs:
