..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

Decisions of 2026-10-21
=======================

All decisions are of 2026-10-21. The background is in the workspace notes
``claude/kernel-unit/roadmap.md`` and
``claude/kernel-unit/tla/waitable-boundaries.md`` (the paper check of the
module boundaries against eight kernel objects).

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Topic
     - Decision
   * - Language
     - Plain TLA+ for all library and object modules. PlusCal only as an
       option for scenario models (one process for each test thread).
   * - Location
     - This directory. The specs are a deliverable under review, like the
       code.
   * - CPUs
     - Explicit. The constant ``CPUS`` is a set. One CPU is the default
       (uniprocessor). The same modules serve SMP.
   * - Contract and template
     - ``Scheduler`` is the contract module of the scheduler API that the
       objects call. ``Waitable`` is the template module that the objects
       instantiate. Both are review items.
   * - Wait queue
     - A set with stamps, not a sequence. The order is a definition
       (``Before``). Stamps are normalized after each step. A derived
       ordered view serves traces and tests.
   * - Time
     - No clock. A finite timeout is an environment event. The cost of a
       timeout insertion is a step counter.
   * - Tools
     - TLC from ``tla2tools.jar`` v1.8.0 (pre-release, rev ``d2e1472``),
       pinned by hash (see :external+formalreport:ref:`tla-running-tlc`).
       The style stays readable for Apalache (see :doc:`/design/apalache`).
   * - Method
     - Two parts in each spec (2026-10-28, see :doc:`/design/parts`): the operators follow the code, the properties come from
       the requirements and the documentation (``@source``).
