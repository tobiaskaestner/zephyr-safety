..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

Waitable: the template of the waitable objects
==============================================

.. contents:: On this page
   :local:
   :depth: 2

Scope
-----

- Role: the template module of the kernel objects that a thread can wait
  on. An object module instantiates it with the operators of its resource
  (:tla:mod:`KSem`: ``W == INSTANCE Waitable``, see its section "Template
  operators"). It uses the scheduler contract (``S == INSTANCE
  Scheduler``).
- C code: no function of its own. Its actions follow the take and the give
  that the kernel objects share; the object module names the functions
  (:tla:mod:`KSem`: ``kernel/sem.c``).

Design
------

The template has the actions :tla:def:`Take <Waitable!Take>`, :tla:def:`Give <Waitable!Give>`, :tla:def:`Flush <Waitable!Flush>` and
:tla:def:`ResumeOp <Waitable!ResumeOp>`. Each object gives the template its operators. The parameters
that differ between objects are ``Avail``, ``Consume``, :tla:def:`Select <Scheduler!Select>`,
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
actions :tla:def:`Take <Waitable!Take>`, :tla:def:`Give <Waitable!Give>`, :tla:def:`Flush <Waitable!Flush>`, :tla:def:`ResumeOp <Waitable!ResumeOp>`, :tla:def:`InitOp <Waitable!InitOp>` and
:tla:def:`EnvStep <Waitable!EnvStep>` (the step :tla:def:`Scheduler!EnvNext` in an object model, without the
return from a wait, which is the object's :tla:def:`ResumeOp <Waitable!ResumeOp>`). Its variables are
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

Module Specification
--------------------

.. tla:module-body:: Waitable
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
   :filter: tla_module == "Waitable" and kind == "invariant"
   :columns: id as "Property", expresses as "Expresses", tla_documents as "Documents"
   :colwidths: 45, 40, 15
   :style: table

Evidence
~~~~~~~~

The evidence is in the Formal Verification Report: the checks of the object modules: model checking with TLC in
``verification/mc/kernel/sem`` (see
:external+formalreport:doc:`verification/mc/README`) and the trace
check of the sem unit tests
(:external+formalreport:doc:`verification/trace/README`).
