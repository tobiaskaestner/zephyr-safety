..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

CortexM: model checking
=======================

.. contents:: On this page
   :local:
   :depth: 2

Scope
-----

- Module under test: :external+formal:tla:mod:`CortexM`, the assumption
  module of the Cortex-M platform in the Formal Design Specification.
- Models: :tla:mod:`MCCortexMTest` (the example tests), in
  :file:`spec/tla/verification/mc/arch/arm`.
- Runs: the file :file:`mc.yaml` of the folder. The method of the runs is in
  :doc:`/verification/mc/README`.

The folder has only the example tests. The actions of
:external+formal:tla:mod:`CortexM` change the state, so the models of the
scheduler check them, with :external+formal:tla:mod:`CortexM` as their
platform (:doc:`/verification/mc/kernel/scheduler/README`).

The example tests
-----------------

.. tla:module-body:: MCCortexMTest
   :header: Overview

Test Runs
~~~~~~~~~

.. tlc-runs:: arch/arm
   :module: MCCortexMTest

Results
-------

.. tlc-results:: arch/arm
   :summary:

Test Results
~~~~~~~~~~~~

.. tlc-results:: arch/arm
   :module: MCCortexMTest
