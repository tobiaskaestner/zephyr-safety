..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

CortexM: the Arm Cortex-M platform
==================================

.. contents:: On this page
   :local:
   :depth: 2

Scope
-----

- Role: an assumption module, the world below the scheduler. :tla:mod:`Scheduler`
  instantiates it (``PF == INSTANCE CortexM``).
- C code: ``include/zephyr/arch/arm/asm_inline_gcc.h`` (``arch_irq_lock()``,
  ``arch_irq_unlock()``), ``include/zephyr/arch/arm/irq.h``,
  ``arch/arm/core/cortex_m/swap_helper.S``, ``exc_exit.c`` and the headers
  ``arch/arm/include/cortex_m/exception.h`` and ``kernel_arch_func.h``.

Design
------

The module :tla:mod:`CortexM` is the world below the scheduler. It is an assumption
module: it states only what ``kernel/sched.c`` relies on. Each item that
rests on the architecture code or on a document has the tag ``@assumption``
with that location. It has the CPUs, the ISRs and their CPUs, the outer
interrupt lock (``irq_lock()`` outside a kernel call) and the two variants
of the context switch on Cortex-M: ``CONFIG_USE_SWITCH`` (the switch is in
the step of the reschedule point) and ``arch_swap()`` with PendSV (the step
PendSV selects later, and ISRs can run in the gap).

Module Specification
--------------------

.. tla:module-body:: CortexM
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
   :filter: tla_module == "CortexM" and kind == "invariant"
   :columns: id as "Property", expresses as "Expresses", tla_documents as "Documents"
   :colwidths: 45, 40, 15
   :style: table

Evidence
~~~~~~~~

The evidence is in the Formal Verification Report: model checking with TLC
(:external+formalreport:doc:`verification/mc/arch/arm/README`: the example
tests :external+formalreport:tla:mod:`MCCortexMTest`, with their runs and
results; the models of the scheduler check the actions) and the type check
of Apalache (:external+formalreport:doc:`verification/apalache/README`).
