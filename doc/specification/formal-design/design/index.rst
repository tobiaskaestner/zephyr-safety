..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

The design of the library
#########################

The design note of the TLA+ library in ``spec/tla`` of the safety
repository: the purpose of the model, the entities, the module structure, the grain, the style for Apalache, the two
parts of a spec, the conventions, the Kconfig rules and the open points. The
design of the modules of one folder is on the page of that folder, next to
the modules (:doc:`/README`). Until 2026-11-06 this text was the file
``spec/tla/README.rst``. The decisions of 2026-10-21 on the library are in the appendix
:doc:`/methodology/appendix-decisions`.

Status: design note of 2026-10-21 (roadmap step 2.0). ``kernel/WaitQueue``,
``kernel/Timeout``, ``arch/arm/CortexM`` (until 2026-11-06 ``lib/Platform``)
and ``kernel/Scheduler`` exist and are checked alone
(``verification/mc/kernel/waitqueue/MCWaitQueue``,
``verification/mc/kernel/timeout/MCTimeout``,
``verification/mc/kernel/scheduler/MCScheduler``) and by example tests
(``verification/mc/kernel/waitqueue/MCWaitQueueTest``,
``verification/mc/kernel/timeout/MCTimeoutTest``,
``verification/mc/arch/arm/MCCortexMTest``,
``verification/mc/kernel/scheduler/MCSchedulerTest``). :tla:mod:`CortexM` is at
coarse grain since 2026-10-29: the interrupt lock and the two variants of the
context switch. Fine grain adds the IPIs and the lock owners (roadmap step 5).
Round B (2026-10-29) added the swap data in both directions, the wait queue
head, ``z_unpend_all()``, the ordered walk with a stop, the wake of one thread
with its precondition, the join queue, the fault-model step :tla:def:`WaitqInit <Scheduler!WaitqInit>`, the
``@kconfig`` tags and the coverage check (see :doc:`kconfig`). The k_sem slice
(roadmap step 2, 2026-10-30) added ``kernel/Waitable`` (minimal: what :tla:mod:`KSem`
needs), ``kernel/KSem`` with its own :tla:def:`Init <KSem!Init>`, :tla:def:`Next <KSem!Next>` and :tla:def:`Spec <KSem!Spec>` (the
environment is :tla:def:`Scheduler!EnvNext`), the models
``verification/mc/kernel/sem/MCKSem`` and the mutants
``verification/mc/kernel/sem/MCKSemMutants``, and the trace check of the sem
unit tests (``verification/trace/``, see :external+formalreport:doc:`verification/trace/README`).
The k_sem proof of concept of the workspace notes
(``claude/kernel-unit/tla/``) is replaced.

.. toctree::
   :maxdepth: 2

   purpose
   entities
   module-structure
   grain
   apalache
   parts
   conventions
   kconfig
   open-points
