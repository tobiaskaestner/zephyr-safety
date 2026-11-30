..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

Conventions
===========

Names
   An action that models a C function has the name of the function
   without the prefix (``Give`` for ``z_impl_k_sem_give()``) and the tag
   ``@c-function``. Properties have a name that states the rule
   (:tla:def:`NoWaitWhileAvailable <KSem!NoWaitWhileAvailable>`).

Comments
   The comment block directly before a top-level definition is its
   documentation, in RST. The Sphinx extension in ``doc/_extensions/``
   renders it. Tags at the end of the block, one on each line:

   .. code-block:: none

      \* @expresses ZEP-SRS-5-3
      \* @source ZEP-SRS-2-13
      \* @kind invariant
      \* @c-function z_impl_k_sem_give
      \* @expected violation
      \* @grain fine
      \* @kconfig CONFIG_USE_SWITCH
      \* @assumption arch/arm/core/cortex_m/exc_exit.c:57 (the reason)

   ``@expresses`` names a requirement that the definition expresses (one
   UID on each line). ``@source`` names the source of a property of the
   property part, one on each line: a requirement UID (the doc extension
   also makes it an ``expresses`` link) or ``doc:<page>`` for a document.
   ``@kind`` is one of:

   - ``action``: a step of the system, usually the model of a C function
     (with ``@c-function``). It is part of :tla:def:`Next <KSem!Next>`.
   - ``action-property``: a rule for each step (``[][A]_v``). TLC checks
     it as a ``PROPERTY`` and reports "Action property ... is violated".
   - ``invariant``, ``liveness``, ``probe``: the other properties.
   - ``definition``: a helper (the default).

   A property that expresses a design rule is in ``kernel/``, ``arch/`` or
   ``lib/``, so that the documents show it. ``verification/mc/`` has only what
   belongs to one model run: the constants, the environment and the probes
   (in the variant ``Reach``). A
   model checks a library property through an alias (``Prop_AddIsFifo ==
   WQ!AddIsFifo``).

   ``@expected violation`` marks a property that TLC must find false (a
   documented limit, or a probe that shows a state is reachable).

   ``@grain fine`` marks an action whose step is finer than the grain of its
   module (see :doc:`/design/grain`). The values are ``coarse`` and
   ``fine``. A module without the tag has coarse grain.

   ``@kconfig`` names a Kconfig option: on a constant, the option that the
   constant models; on a property, the option under which it applies (see
   :doc:`/design/kconfig`). The doc extension shows it and sets the need field
   ``tla_kconfig``. A tag line can name more than one option.

   ``@assumption`` marks an item of an assumption module (:tla:mod:`CortexM`):
   the code location or the document that the item rests on, and a short
   reason in parentheses. One location on each line.

TLC and nested instances
   ``UNCHANGED PF!platVars``, where :tla:def:`platVars <CortexM!platVars>` is a tuple of the
   variables of an instance of an instance, fails in TLC with "the
   identifier ... is either undefined or not an operator". Name the
   variables (``UNCHANGED <<irqNest, pendsv>>``). An operator of the
   instance with a prime (``PF!SwitchPending(c)'``) works.

Names of the modules of ``verification/mc/`` (2026-11-06)
   The model of a module ``<Subject>`` of the spec is
   ``MC<Subject>.tla``. A module with another purpose for the same subject
   is a variant ``MC<Subject><Variant>.tla`` in the same folder:

   - ``Test``: the example tests (see below).
   - ``Reach``: the reachability probes of the model (``MCKSemReach``,
     ``MCSchedulerReach``, ``MCTimeoutReach``, ``MCWaitQueueReach``). The
     module extends the model and adds only the probes ``Reach_*``; its
     configurations are the runs with ``expect: probes``. The model itself
     has no probes.
   - ``Mutants``: the model mutants (``MCKSemMutants``).
   - ``Gen``: the model of the generated unit tests (``MCKSemGen``, which
     extends ``MCKSemReach``: each generated test is the counterexample of
     a probe).
   - ``Refinement``: the check that the fine-grain module of an object
     refines its coarse-grain module (see :doc:`/design/grain`).

   ``scripts/tla/mc_runs.py`` has the list of the variants
   (``VARIANTS``). The Kconfig coverage counts only the models
   ``MC<Subject>``. A name has no ``-`` (a module name of TLA+ is an
   identifier) and no ``_``: the configuration of a module is
   ``configs/<module>_<config>.cfg``, and the first ``_`` separates the two.

Model configurations
   A ``.cfg`` in ``configs/`` for each scenario, for an object one for each
   twister scenario of the unit test app of the object, with the same
   Kconfig options as constants.

Example tests (decided on 2026-10-26)
   Each module of ``kernel/`` and ``arch/`` has a test module
   ``verification/mc/<folder>/MC<Module>Test.tla`` with the configuration
   ``verification/mc/<folder>/configs/MC<Module>Test_default.cfg`` and the
   run ``MC<Module>Test:default`` with ``expect: pass`` in the ``mc.yaml``
   of the folder. The test
   module evaluates the queries and the helpers of the module on chosen states
   and compares each value with the expected value: ``Check(name, got, want)
   == Assert(got = want, <<name, "got", got, "want", want>>)``. It covers at
   least the empty case, one element, the order or priority rule in both
   directions, and each helper that computes a cost.

   The models and the tests check different things. An invariant checks a
   rule in each reachable state. A test fixes single values that a rule
   alone does not fix. Example: :tla:def:`Before <WaitQueue!Before>` with the wrong direction of the
   priority is still a total order. ``MCWaitQueue`` passes with this
   defect, and ``MCWaitQueueTest`` fails ("prio: Best", got ``t1``, want
   ``t2``). :tla:def:`Scheduler!Choices` with a reversed tie rule passes
   ``MCScheduler`` and fails ``MCSchedulerTest`` ("up: current wins a tie").

   The tests are invariants of a spec with one state (``Init == unused =
   0``, ``Next == UNCHANGED unused``), not ``ASSUME`` statements. SANY gives an
   expression of an instance of a module with variables the expression level 1, also
   if each variable is replaced by a constant, and it rejects such an
   ``ASSUME``. TLC sees the same invariants as constant formulas and warns
   that an ``ASSUME`` is better. The warning has no effect on the result.
   An action (with primes) cannot be evaluated on fixed states. The models
   check the actions.

Expected results
   The files ``mc.yaml`` list each run of a model with its expected result
   (pass, or the name of the property that fails). The run script compares the
   results with these files. A difference fails the run, as the test inventory
   of the unit tests does.
