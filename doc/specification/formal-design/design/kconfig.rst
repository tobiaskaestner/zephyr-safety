..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

Kconfig
=======

Decided on 2026-10-28 (roadmap, "Kconfig in the TLA+ library", from the
research ``research/kconfig-family/`` of the workspace notes). A Kconfig
option has one of five kinds, and each kind has its place in the specs. The
name in parentheses is the value of the key ``kind`` in
``verification/mc/kconfig.yaml``:

.. list-table::
   :header-rows: 1
   :widths: 30 40 30

   * - Kind
     - Place in the spec
     - Examples
   * - 1. No effect at the level of the model: an implementation choice
       with the same visible behavior (``no-effect``).
     - Not in the spec. A comment says that the module covers all values.
       The unit tests check each scenario.
     - ``CONFIG_WAITQ_SIMPLE`` / ``_SCALABLE``
   * - 2. Changes the behavior (``behavior``).
     - A ``CONSTANT`` and a predicate that guards a branch of an action.
       Each ``.cfg`` fixes the value and matches one twister scenario.
     - ``CONFIG_USE_SWITCH`` (``CortexM!UseSwitch``), the timeout
       backend, ``CPUS``
   * - 3. A condition that a safe system must meet (``condition-of-use``).
     - ``ASSUME`` for a structural limit. The premise of a property for an
       assumption of use, with a configuration that shows the failure. It
       goes into the safety manual.
     - the heap size of the timeouts (``minheap_full``)
   * - 4. An initial value that the API can change at run time
       (``initial-value``).
     - The initial value of a variable.
     - ``CONFIG_TIMESLICE_SIZE``
   * - 5. Adds only checks (``checks-only``).
     - The fault model: a constant that selects a panic, an error code or
       undefined behavior for a misuse. It comes with the specs of the
       objects.
     - ``CONFIG_ASSERT``, ``CONFIG_RUNTIME_ERROR_CHECKS``

The rules:

- A property that applies only under an option has a guard
  (``Prop == Kconfig => P``), so that the document shows the condition,
  and the tag ``@kconfig`` with the option.
- Each constant of kind 2, 3 or 4 has the tag ``@kconfig CONFIG_X``. A tagged
  constant has its own ``CONSTANT`` statement with a doc comment at column
  0, so that the doc extension and the coverage check read the tag. Round A
  (2026-10-29) tagged ``CortexM!UseSwitch``, round B the other constants
  (``CPUS``, ``Backend``, ``HeapCapacity``) and the guarded properties
  (:tla:def:`RqStampsNormal <Scheduler!RqStampsNormal>`, :tla:def:`HeapWithinCapacity <Timeout!HeapWithinCapacity>`, :tla:def:`NoPendSVWithSwitch <CortexM!NoPendSVWithSwitch>`).
  An option of kind 1 has no tag, only a comment (:tla:mod:`WaitQueue`: the wait
  queue backends; :tla:def:`Scheduler!RqBefore`: the run queue backends).
- TLC checks product by product: one run for each twister scenario. SANY
  accepts only a constant expression for a ``CONSTANT`` of a module with
  variables, so a ``.cfg`` cannot give a family. Apalache can check a
  family with ``--cinit`` (mostly integer ranges).
- The coverage check: each option that a spec names in a ``@kconfig`` tag
  has a ``.cfg`` for each relevant value, or a stated reason. The
  values are in ``verification/mc/kconfig.yaml``, and
  ``scripts/tla/kconfig_coverage.py`` reports the gaps (:external+formalreport:ref:`tla-kconfig-coverage`).
- An option that the architecture always selects is not a constant: the
  spec states it as an ``@assumption`` (``CONFIG_SWAP_NONATOMIC`` is ``y``
  on each Cortex-M).
