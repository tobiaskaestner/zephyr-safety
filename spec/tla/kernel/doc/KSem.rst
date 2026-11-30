..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

KSem: the semaphore
===================

.. contents:: On this page
   :local:
   :depth: 2

Scope
-----

- Role: an object module, the contract module of :dox_api:`k_sem`. It
  instantiates the template :tla:mod:`Waitable` (``W == INSTANCE Waitable``) on the
  scheduler contract (``S == INSTANCE Scheduler``).
- C code: :file:`kernel/sem.c`, the functions ``z_impl_k_sem_init()``,
  ``z_impl_k_sem_give()``, ``z_impl_k_sem_take()`` and
  ``z_impl_k_sem_reset()``.

Design
------

:tla:mod:`KSem` is the contract module of :file:`kernel/sem.c`, the first object of the
library. It instantiates the template module :tla:mod:`Waitable` (:file:`spec/tla/kernel`)
on the scheduler contract, at coarse grain. Its property part expresses
requirements ``ZEP-SRS-5-*``. The guards ``IsrWaits`` and ``ReInit`` are
assumptions of use. By decision D27 they move into a client module
(:file:`clients/KSemClient.tla`), which does not exist yet.

Module Specification
--------------------

.. tla:module-body:: KSem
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
   :filter: tla_module == "KSem" and kind == "invariant"
   :columns: id as "Property", expresses as "Expresses", tla_documents as "Documents"
   :colwidths: 45, 40, 15
   :style: table

Action properties
~~~~~~~~~~~~~~~~~

.. needtable::
   :types: prop
   :filter: tla_module == "KSem" and kind == "action-property"
   :columns: id as "Property", expresses as "Expresses", tla_documents as "Documents"
   :colwidths: 45, 40, 15
   :style: table

Liveness properties
~~~~~~~~~~~~~~~~~~~

.. needtable::
   :types: prop
   :filter: tla_module == "KSem" and kind == "liveness"
   :columns: id as "Property", expresses as "Expresses", tla_documents as "Documents"
   :colwidths: 45, 40, 15
   :style: table

Evidence
~~~~~~~~

The evidence is in the Formal Verification Report: model checking with TLC
(:external+formalreport:doc:`verification/mc/kernel/sem/README`: the model
:external+formalreport:tla:mod:`MCKSem`, the probes
:external+formalreport:tla:mod:`MCKSemReach`, the mutants
:external+formalreport:tla:mod:`MCKSemMutants` and the example tests
:external+formalreport:tla:mod:`MCKSemTest`, with their runs and results) and the trace check of the
sem unit tests against the model
(:external+formalreport:doc:`verification/trace/README`).
