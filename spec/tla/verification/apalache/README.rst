..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

Apalache checks (``spec/tla/verification/apalache``)
====================================================

Apalache 0.62.4 (``scripts/tla/apalache.sha256``) needs Java 17 or later.
``scripts/tla/run_apalache.sh`` runs the lines of
``verification/apalache/expected.txt`` and compares each result with the
expected result. See :doc:`/verification/apalache/README`.

.. code-block:: console

   scripts/tla/run_apalache.sh              # all lines (about one hour)
   scripts/tla/run_apalache.sh APWaitQueue  # the lines of one module

Run one Apalache or TLC process at a time on a small host. The script
limits each run to 3 GB (``APALACHE_MEM``).

Research only, not evidence (``scripts/tla/TOOLS.rst``). This is the state of
2026-10-31. The lab run ``apalache-runs/20261031-d590599`` gives 41 of 41
lines as expected.

- **Type check** (2026-10-31). :external+formal:tla:mod:`CortexM`, :external+formal:tla:mod:`Timeout`, :external+formal:tla:mod:`WaitQueue`,
  :external+formal:tla:mod:`Scheduler` and :external+formal:tla:mod:`KSem` pass, since the decisions D15 (``NoThread``
  for :external+formal:tla:def:`WaitQueue!Head` and :external+formal:tla:def:`WalkStop <WaitQueue!WalkStop>`) and D16 (``FunAsSeq`` in
  :external+formal:tla:def:`WaitQueue!Ordered` and :external+formal:tla:def:`Waitable!Flush`). :external+formal:tla:mod:`Waitable` is a
  template and type-checks only through an object module.
- **Inductive invariants.** Each module in ``verification/apalache/`` writes
  an inductive invariant ``IndInv`` and checks three obligations: ``Init =>
  IndInv`` (length 0), ``IndInv /\ Next => IndInv'`` (initial predicate
  ``IndInv``, length 1) and ``IndInv => Inv`` (length 0). The library modules
  have no :external+formal:tla:def:`Next <KSem!Next>`. The checks use the :external+formal:tla:def:`Next <KSem!Next>` of the model module of
  ``verification/mc/``, with the constants of one configuration.
- ``verification/apalache/APWaitQueue``: :external+formal:tla:def:`StampsNormal <WaitQueue!StampsNormal>` with the types is
  inductive for the :external+formal:tla:def:`Next <KSem!Next>` of
  ``verification/mc/kernel/waitqueue/MCWaitQueue`` (3 threads, 2 objects, 3
  priorities). It implies :external+formal:tla:def:`OrderIsTotal <WaitQueue!OrderIsTotal>`, :external+formal:tla:def:`RanksDistinct <WaitQueue!RanksDistinct>` and
  :external+formal:tla:def:`BestIsHead <WaitQueue!BestIsHead>`. :external+formal:tla:def:`OrderIsTotal <WaitQueue!OrderIsTotal>` alone is not inductive.
- ``verification/apalache/APScheduler``: :external+formal:tla:def:`PendingIsQueued <Scheduler!PendingIsQueued>` with
  :external+formal:tla:def:`CurIsReady <Scheduler!CurIsReady>`, :external+formal:tla:def:`RqStampsNormal <Scheduler!RqStampsNormal>`, :external+formal:tla:def:`StampsNormal <WaitQueue!StampsNormal>`, :external+formal:tla:def:`ArmedOnce <Timeout!ArmedOnce>` and the
  types is inductive for the :external+formal:tla:def:`Next <KSem!Next>` of
  ``verification/mc/kernel/scheduler/MCScheduler`` with the constants of
  ``small`` and of ``default``. The module extends ``MCScheduler`` (Apalache
  rejects an instance chain of three levels with an operator for a constant)
  and splits :external+formal:tla:def:`Next <KSem!Next>` into groups, one run for each group. The lines remove
  the symmetry set ``SymThreadsObjs`` of ``MCScheduler`` (key ``omit=``): it
  is a set of functions on threads and objects together, and Apalache has no
  type for it.

- The workspace notes have one more check (2026-10-21, no line here): the
  cost bound of :external+formal:tla:mod:`Timeout` for both backends and the capacities 1 to 3
  in one run (``--cinit``, length 6,
  ``research/kconfig-family/apalache/MCTimeoutApa.tla``).

These results hold for all lengths of a behavior, but only for the
constants of the line. They do not replace the small-scope arguments for
other sizes.
