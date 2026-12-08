..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

Timeout: the timeout queue
==========================

.. contents:: On this page
   :local:
   :depth: 2

Scope
-----

- Role: a library module of the kernel. :tla:mod:`Scheduler` instantiates it
  (``TO == INSTANCE Timeout WITH Entries <- Threads``) for the timeouts of
  the waiting threads.
- C code: ``kernel/timeout.c``, the backends of the timeout queue
  (``kernel/timeout/list.h``, ``bucket.h``, ``minheap.h``, ``skiplist.h``,
  ``wheel.h``) and ``include/zephyr/drivers/timer/system_timer.h``.

Design
------

The model has no clock. A thread that waits with a finite timeout has a
timeout entry. The action :tla:def:`Scheduler!ThreadTimeout(c) <Scheduler!ThreadTimeout>` expires the first
entry of the timeout queue.
``K_FOREVER`` makes no entry. ``K_NO_WAIT`` never pends.

For a thread wait, an atomic :tla:def:`ThreadTimeout <Scheduler!ThreadTimeout>` is equal to the two-step
dispatch of ``kernel/timeout.c``: if a give wins, the handler finds nothing
to do. For the timer object this is not true (finding F1 of the paper
check). Thus :tla:mod:`Timeout` offers the atomic form for coarse grain and a two-step
form for the timer model (roadmap step 4).

Bounds of time are step counters, not times:

- :tla:mod:`Timeout` counts the entries that an insertion passes. The timeout list
  of ``kernel/timeout.c`` is sorted, so the cost is linear in the number of
  active timeouts. An invariant bounds the counter.
- The observation record of each action counts the work under the lock
  (wakes, walk steps). Invariants bound these counters by the number of
  waiters and the size of the resource.

These counters are the model side of the draft bound requirements
(``DRAFT-BND-*`` in the workspace notes).

A wake of more than one waiter cancels one timeout for each woken
waiter in one critical section. :tla:def:`Timeout!CancelSet` gives this cost:
``k`` removals from a queue with ``n`` entries (exact for ``DLIST``, an
upper bound for ``MINHEAP``), with the bound ``n`` times the bound of one
removal.

The liveness of a timeout needs a condition. The model has no clock, so a new
timeout can go in front of an armed timeout again and again: TLC found such a
behavior for :tla:def:`TimedWaitEnds <Scheduler!TimedWaitEnds>` in the first run of
``verification/mc/kernel/scheduler/MCScheduler``. Real time permits only a
finite number of earlier deadlines (non-Zeno). Thus
:tla:def:`Scheduler!TimedWaitEnds` states: if eventually no new timeout goes in front
of the timeout of ``t``, the wait of ``t`` ends.

In ``verification/mc/kernel/timeout/MCTimeout``, the invariant :tla:def:`CostBounded <Timeout!CostBounded>`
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

Module Specification
--------------------

.. tla:module-body:: Timeout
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
   :filter: tla_module == "Timeout" and kind == "invariant"
   :columns: id as "Property", expresses as "Expresses", tla_documents as "Documents"
   :colwidths: 45, 40, 15
   :style: table

Evidence
~~~~~~~~

The evidence is in the Formal Verification Report: model checking with TLC
(:external+formalreport:doc:`verification/mc/kernel/timeout/README`: the model
:external+formalreport:tla:mod:`MCTimeout`, the probes
:external+formalreport:tla:mod:`MCTimeoutReach` and the example tests
:external+formalreport:tla:mod:`MCTimeoutTest`, with their runs and results)
and the type check of Apalache
(:external+formalreport:doc:`verification/apalache/README`).
