.. Copyright (c) 2026 inovex GmbH
.. SPDX-License-Identifier: Apache-2.0

Trace checks
############

A trace check shows that a recorded run of the real code is a behavior of a
contract module (the relation *abstracts*). Today one object has a trace
check: k_sem (:file:`KSemTrace.tla` against :external+formal:tla:mod:`kernel/KSem.tla <KSem>`).

The parts:

- The trace hook of the unit tests
  (:file:`tests/kernel/unit/common/include/kernel_unit_trace.h`, fake group
  ``trace``, ``CONFIG_KERNEL_UNIT_TRACE``). The sem app has three trace
  scenarios (tag ``trace`` in its :file:`testcase.yaml`):
  ``kernel.unit.sem.trace``, ``.trace_poll`` and ``.trace_no_runtime_checks``.
  Each trace build also writes :file:`trace_kconfig.json` beside the traces:
  the values in its ``.config`` of the Kconfig symbols that the ``@kconfig``
  tags of :external+formal:tla:mod:`kernel/KSem.tla <KSem>` and of its library modules name
  (:file:`scripts/tla/kconfig_snapshot.py`, called by ``kernel_unit_trace_kconfig()``
  in :file:`cmake/modules/kernel_unit.cmake`).
- The recorded traces, one NDJSON file for each test and configuration:
  :file:`ksem/<config>/<test>.ndjson`, and :file:`ksem/<config>/kconfig.json`, the
  :file:`trace_kconfig.json` of the build. They are in the repository, so that the
  check runs without a build, and a change of the code or of a test shows as
  a diff of a trace.
- :file:`KSemTrace.tla`: reads one trace at run time and checks it (see its
  header).
- :file:`expected.txt`: the expected verdict of each trace.
- :file:`scripts/tla/check_traces.py`: ``record`` writes the traces from a twister
  run (it takes the folder name of a configuration from the Kconfig values:
  ``default``, ``poll`` or ``no_runtime_checks``), ``check`` runs TLC on each
  trace and compares the verdicts. The constants ``Poll``, ``RuntimeChecks``
  and ``Backend`` of the TLC configuration come from the :file:`kconfig.json` of
  the folder, through ``../mc/kconfig.yaml``. The constants ``UseSwitch``,
  ``CPUS`` and ``HeapCapacity`` stay explicit in :file:`KSemTrace.tla`: the
  ``.config`` of the ``unit_testing`` architecture has no
  :kconfig:option:`CONFIG_USE_SWITCH`, the one CPU is the name ``c1`` in a trace, and the
  heap size matters only with :kconfig:option:`CONFIG_TIMEOUT_BACKEND_MINHEAP`. The module
  also checks (``ASSUME``) that the ``test`` line of each trace has the same
  ``poll`` and ``rtc`` values as the constants. ``coverage`` lists the branches of the step
  actions that the accepted traces reach.
- :file:`scripts/tla/ksem_trace_mutants.py`: the code mutants of :file:`kernel/sem.c`
  against the unit tests and the trace check.

.. code-block:: console

   west twister -T tests/kernel/unit/sem -p unit_testing -O build/twister-sem
   scripts/tla/check_traces.py record build/twister-sem
   export TLA2TOOLS=/path/to/tla2tools.jar
   scripts/tla/check_traces.py check

(In a worktree of the safety repository, give twister also
``-x=ZEPHYR_MODULES=<worktree>``.)

``check`` also writes :file:`<out>/results.tsv` (``trace``, ``expected``,
``result``, ``verdict``, ``events``, ``distinct``, ``depth``,
``seconds``; one row for each trace). The run tool of the kind
``tlaplus`` runs the check as the experiment ``trace-ksem`` of the study
``code-conformance`` in a lab space, with the pinned jar, the selftest and
the TLC lock of the lab space (see :file:`scripts/tla/TOOLS.rst`, "Runs in a lab
space"):

.. code-block:: console

   python3 safety/scripts/probatrix/study.py tlaplus campaign run \
       safety/validation/formal/kernel-spec/st-code-conformance/ex-trace-ksem

The record format
*****************

Each line is one JSON object. The field ``ev`` gives its kind. A thread is
``t1``, ``t2``, ... (the index in the reference fake of the scheduler, or
``t1`` for the test thread without it), the ISR is ``i1``, an object is
``s1``, ``s2``, ... in the order of its first call.

.. list-table::
   :header-rows: 1
   :widths: 12 40 48

   * - ``ev``
     - Fields
     - Meaning
   * - ``test``
     - ``suite``, ``name``, ``config`` (``poll``, ``rtc``, ``assert``)
     - The start of a test (a ztest rule).
   * - ``sem``
     - ``id``, ``init``; ``count``, ``limit`` if ``init``
     - An object at its first call. ``init`` is false if the first call is
       an init: the memory has no value then.
   * - ``setup``
     - ``ref``; with ``ref``: ``current``, ``preempt_ok``, ``threads``
       (``id``, Zephyr ``prio``, ``state``, ``on``, ``stamp``,
       ``ready_seq``, ``armed``, ``deadline``, ``armed_seq``, ``ret``)
     - The state of the scheduler before the first call. Without the
       reference fake, only ``ref`` false.
   * - ``call``
     - ``op`` (``init``, ``give``, ``take``, ``reset``), ``actor``, ``obj``;
       ``timeout`` (``NO_WAIT``, ``FOREVER``, ``TICKS``); ``args``
     - The start of an API call (a wrapper in the test source).
   * - ``fake``
     - ``fn``, ``obj``, ``arg``, ``ret``, ``res``; ``thread``, ``data``,
       ``bad``
     - A call of the unit into the lock or the scheduler: the function,
       the object, the argument that the contract fixes (the swap return
       value, the timeout as -1 or 1, the poll state), the return value
       (1 or 0 for a bool), the count at the call, the woken thread (with
       the reference fake), ``data`` 1 if swap data was given, ``bad`` if
       the hook found a release of another lock or with another key.
   * - ``pend_ret``
     - ``actor``, ``obj``, ``ret``
     - ``z_pend_curr()`` returns to the waiting thread.
   * - ``ret``
     - ``op``, ``actor``, ``obj``, ``ret`` (1: no return value);
       ``count``, ``limit`` if the object has a value
     - The end of an API call.
   * - ``env``
     - ``op`` (:external+formal:tla:def:`ThreadTimeout <Scheduler!ThreadTimeout>`, :external+formal:tla:def:`Abort <Scheduler!Abort>`), ``thread``
     - A step of the environment that the reference fake runs.
   * - ``panic``
     - ``cause``
     - The fake ``z_pend_curr()`` refused a call in an ISR (the real
       scheduler panics). The hook writes no more lines for this test.
   * - ``end``
     -
     - The end of a test.

The ``fake`` lines are the call record ``obs.calls`` of :external+formal:tla:mod:`kernel/Waitable.tla <Waitable>`:
the trace check compares them one by one with the calls of the model step.
