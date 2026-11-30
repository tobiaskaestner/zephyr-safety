..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

Scheduler: model checking
=========================

.. contents:: On this page
   :local:
   :depth: 2

Scope
-----

- Module under test: :external+formal:tla:mod:`Scheduler`, the contract
  module of the scheduler in the Formal Design Specification, with the
  modules it instantiates (:external+formal:tla:mod:`WaitQueue`,
  :external+formal:tla:mod:`Timeout`, :external+formal:tla:mod:`CortexM`).
- Models: :tla:mod:`MCScheduler` (the model), :tla:mod:`MCSchedulerReach`
  (the probes) and :tla:mod:`MCSchedulerTest` (the example tests), in
  :file:`spec/tla/verification/mc/kernel/scheduler`.
- Runs: the file :file:`mc.yaml` of the folder. The method of the runs is in
  :doc:`/verification/mc/README`.

The model has no mutant module: its mutants are configurations of
:tla:mod:`MCScheduler` (the constant ``MCMutant``), so they are among its runs
(``expect: detected``).

The model
---------

.. tla:module-body:: MCScheduler
   :header: Overview

Module Runs
~~~~~~~~~~~

.. tlc-runs:: kernel/scheduler
   :module: MCScheduler

The probes
----------

.. tla:module-body:: MCSchedulerReach
   :header: Overview

Probe Runs
~~~~~~~~~~

.. tlc-runs:: kernel/scheduler
   :module: MCSchedulerReach

The example tests
-----------------

.. tla:module-body:: MCSchedulerTest
   :header: Overview

Test Runs
~~~~~~~~~

.. tlc-runs:: kernel/scheduler
   :module: MCSchedulerTest

Results
-------

.. tlc-results:: kernel/scheduler
   :summary:

Module Results
~~~~~~~~~~~~~~

.. tlc-results:: kernel/scheduler
   :module: MCScheduler

Probe Results
~~~~~~~~~~~~~

.. tlc-results:: kernel/scheduler
   :module: MCSchedulerReach

Test Results
~~~~~~~~~~~~

.. tlc-results:: kernel/scheduler
   :module: MCSchedulerTest
