..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

.. _tla-wait-queue:

WaitQueue: the wait queues
==========================

.. contents:: On this page
   :local:
   :depth: 2


Scope
-----

- Role: a library module of the kernel. :tla:mod:`Scheduler` instantiates it
  (``WQ == INSTANCE WaitQueue``) for the wait queues of all kernel objects.
  The object modules use it through the scheduler contract.
- C code: the wait queue backends ``z_priq_simple_add()``,
  ``z_priq_simple_best()``, ``z_priq_simple_remove()``
  (``CONFIG_WAITQ_SIMPLE``) and ``z_priq_rb_add()``, ``z_priq_rb_best()``,
  ``z_priq_rb_remove()`` (``CONFIG_WAITQ_SCALABLE``), the queries
  ``z_waitq_head()`` and ``z_waitq_head_locked()``, the walk
  ``z_sched_waitq_walk()`` and the priority change ``z_thread_prio_set()``.


Design
------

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

:tla:def:`Before <WaitQueue!Before>` reads like the requirement text: higher priority first, then
FIFO. ``pendedOn`` is a function, so a thread waits on at most one object by
construction. The walk of ``z_sched_waitq_walk()`` is a separate
operator (:tla:def:`Walked <WaitQueue!Walked>`, :tla:def:`WalkStop <WaitQueue!WalkStop>`): it follows the wait queue order with
both backends and stops at the first waiter for which ``walk_func``
returns non-zero. ``CONFIG_WAITQ_SCALABLE`` changes only what a callback
can do in the walk (no removal before the last step), not the order.
:tla:def:`Head(o) <WaitQueue!Head>` is the query ``z_waitq_head()``, with the value ``NoThread``
if no thread waits. :tla:mod:`WaitQueue` does not extend ``Sequences``, so that
the name :tla:def:`Head <WaitQueue!Head>` is free.

**Normalization.** Stamps grow without a limit, and TLC needs a finite
state space. After each step, the stamps are renumbered to their rank
(``1`` to ``|W|`` over all waiters). Two states that differ only in the
absolute stamp values become one state. A separate, bounded model can keep
real stamps with a wrap, to examine the renumbering of ``next_order_key``
in ``z_priq_rb_add()`` (an ``int``, the wrap is a signed overflow).

Higher priority means a lower number in Zephyr. :tla:def:`Before <WaitQueue!Before>` uses the model
value ``prio`` with "greater is higher". :tla:def:`Scheduler!ToZephyr` and
:tla:def:`Scheduler!FromZephyr` are the only conversion, so that the review
compares one rule.

Module Specification
--------------------

.. tla:module-body:: WaitQueue
   :header: Overview
   :property-needs:

Traceability
------------

The model properties of the module, the requirements that each one
expresses and the documents that it comes from (``@source doc:``), one
table for each kind. Each property states the expected
behavior. A run that violates one is a finding of the Formal
Verification Report.

Invariants
~~~~~~~~~~

.. needtable::
   :types: prop
   :filter: tla_module == "WaitQueue" and kind == "invariant"
   :columns: id as "Property", expresses as "Expresses", tla_documents as "Documents"
   :colwidths: 45, 40, 15
   :style: table

Action properties
~~~~~~~~~~~~~~~~~

.. needtable::
   :types: prop
   :filter: tla_module == "WaitQueue" and kind == "action-property"
   :columns: id as "Property", expresses as "Expresses", tla_documents as "Documents"
   :colwidths: 45, 40, 15
   :style: table

Evidence
~~~~~~~~

The evidence is in the Formal Verification Report: model checking with TLC
(:external+formalreport:doc:`verification/mc/kernel/waitqueue/README`: the
model :external+formalreport:tla:mod:`MCWaitQueue`, the probes
:external+formalreport:tla:mod:`MCWaitQueueReach` and the example tests
:external+formalreport:tla:mod:`MCWaitQueueTest`, with their runs and
results) and the type check of Apalache
(:external+formalreport:doc:`verification/apalache/README`).
