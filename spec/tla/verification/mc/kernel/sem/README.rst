..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

KSem: model checking
====================

.. contents:: On this page
   :local:
   :depth: 2

Scope
-----

- Module under test: :external+formal:tla:mod:`KSem`, the contract module of
  :dox_api:`k_sem` in the Formal Design Specification.
- Models: :tla:mod:`MCKSem` (the model), :tla:mod:`MCKSemReach` (the probes),
  :tla:mod:`MCKSemMutants` (the mutants) and :tla:mod:`MCKSemTest` (the
  example tests), in :file:`spec/tla/verification/mc/kernel/sem`.
- Runs: the file :file:`mc.yaml` of the folder. The method of the runs is in
  :doc:`/verification/mc/README`.

The model
---------

.. tla:module-body:: MCKSem
   :header: Overview

Module Runs
~~~~~~~~~~~

.. tlc-runs:: kernel/sem
   :module: MCKSem

The probes
----------

.. tla:module-body:: MCKSemReach
   :header: Overview

Probe Runs
~~~~~~~~~~

.. tlc-runs:: kernel/sem
   :module: MCKSemReach

The mutants
-----------

.. tla:module-body:: MCKSemMutants
   :header: Overview

Mutant Runs
~~~~~~~~~~~

.. tlc-runs:: kernel/sem
   :module: MCKSemMutants

The example tests
-----------------

.. tla:module-body:: MCKSemTest
   :header: Overview

Test Runs
~~~~~~~~~

.. tlc-runs:: kernel/sem
   :module: MCKSemTest

Results
-------

.. tlc-results:: kernel/sem
   :summary:

Module Results
~~~~~~~~~~~~~~

.. tlc-results:: kernel/sem
   :module: MCKSem

Probe Results
~~~~~~~~~~~~~

.. tlc-results:: kernel/sem
   :module: MCKSemReach

Mutant Results
~~~~~~~~~~~~~~

.. tlc-results:: kernel/sem
   :module: MCKSemMutants

Test Results
~~~~~~~~~~~~

.. tlc-results:: kernel/sem
   :module: MCKSemTest
