..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

Timeout: model checking
=======================

.. contents:: On this page
   :local:
   :depth: 2

Scope
-----

- Module under test: :external+formal:tla:mod:`Timeout`, the library module
  of the timeouts in the Formal Design Specification.
- Models: :tla:mod:`MCTimeout` (the model), :tla:mod:`MCTimeoutReach` (the
  probes) and :tla:mod:`MCTimeoutTest` (the example tests), in
  :file:`spec/tla/verification/mc/kernel/timeout`.
- Runs: the file :file:`mc.yaml` of the folder. The method of the runs is in
  :doc:`/verification/mc/README`.

The model
---------

.. tla:module-body:: MCTimeout
   :header: Overview

Module Runs
~~~~~~~~~~~

.. tlc-runs:: kernel/timeout
   :module: MCTimeout

The probes
----------

.. tla:module-body:: MCTimeoutReach
   :header: Overview

Probe Runs
~~~~~~~~~~

.. tlc-runs:: kernel/timeout
   :module: MCTimeoutReach

The example tests
-----------------

.. tla:module-body:: MCTimeoutTest
   :header: Overview

Test Runs
~~~~~~~~~

.. tlc-runs:: kernel/timeout
   :module: MCTimeoutTest

Results
-------

.. tlc-results:: kernel/timeout
   :summary:

Module Results
~~~~~~~~~~~~~~

.. tlc-results:: kernel/timeout
   :module: MCTimeout

Probe Results
~~~~~~~~~~~~~

.. tlc-results:: kernel/timeout
   :module: MCTimeoutReach

Test Results
~~~~~~~~~~~~

.. tlc-results:: kernel/timeout
   :module: MCTimeoutTest
