..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

WaitQueue: model checking
=========================

.. contents:: On this page
   :local:
   :depth: 2

Scope
-----

- Module under test: :external+formal:tla:mod:`WaitQueue`, the library
  module of the wait queues in the Formal Design Specification.
- Models: :tla:mod:`MCWaitQueue` (the model), :tla:mod:`MCWaitQueueReach`
  (the probes) and :tla:mod:`MCWaitQueueTest` (the example tests), in
  :file:`spec/tla/verification/mc/kernel/waitqueue`.
- Runs: the file :file:`mc.yaml` of the folder. The method of the runs is in
  :doc:`/verification/mc/README`.

The model
---------

.. tla:module-body:: MCWaitQueue
   :header: Overview

Module Runs
~~~~~~~~~~~

.. tlc-runs:: kernel/waitqueue
   :module: MCWaitQueue

The probes
----------

.. tla:module-body:: MCWaitQueueReach
   :header: Overview

Probe Runs
~~~~~~~~~~

.. tlc-runs:: kernel/waitqueue
   :module: MCWaitQueueReach

The example tests
-----------------

.. tla:module-body:: MCWaitQueueTest
   :header: Overview

Test Runs
~~~~~~~~~

.. tlc-runs:: kernel/waitqueue
   :module: MCWaitQueueTest

Results
-------

.. tlc-results:: kernel/waitqueue
   :summary:

Module Results
~~~~~~~~~~~~~~

.. tlc-results:: kernel/waitqueue
   :module: MCWaitQueue

Probe Results
~~~~~~~~~~~~~

.. tlc-results:: kernel/waitqueue
   :module: MCWaitQueueReach

Test Results
~~~~~~~~~~~~

.. tlc-results:: kernel/waitqueue
   :module: MCWaitQueueTest
