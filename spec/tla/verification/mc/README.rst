..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

Model checking with TLC (``spec/tla/verification/mc``)
======================================================

The folders below this folder are the folders of the spec, as :file:`tests/` of
Zephyr follows the source tree: :doc:`kernel/sem/ <kernel/sem/README>`,
:doc:`kernel/scheduler/ <kernel/scheduler/README>`,
:doc:`kernel/timeout/ <kernel/timeout/README>`,
:doc:`kernel/waitqueue/ <kernel/waitqueue/README>`,
:doc:`arch/arm/ <arch/arm/README>` (the page of each folder has its models,
runs and results). Each folder has the
model of one module and its variants (:external+formal:doc:`design/conventions`),
:file:`configs/` (the ``.cfg`` files) and :file:`mc.yaml` (the runs and their expected
results, as :file:`testcase.yaml` in Zephyr). :file:`kconfig.yaml` in this folder
gives the Kconfig values of the model configurations.

.. _tla-run-targets:

Run targets and the runner
--------------------------

The run targets of this folder run TLC on the runs without the tag
``sensitivity`` with :file:`scripts/tla/run_tlc.sh`. Each folder with a
:file:`mc.yaml` has a target, and each folder above it too:

.. code-block:: console

   cmake --build build/spec --target mc              # all runs
   cmake --build build/spec --target mc-kernel       # kernel/**
   cmake --build build/spec --target mc-kernel-sem   # kernel/sem
   cmake --build build/spec --target mc-selftest     # the selftest of TLC
   cmake -S spec/tla/verification -B build/spec -DTLC_JOBS=3   # 3 processes
   cmake -S spec/tla/verification -B build/spec -DTLC_EXCLUDE_TAGS=slow

A target first parses the models (``sany_spec``, ``sany_mc``), then runs
:file:`run_tlc.sh` once for its folder (``TLC_FOLDER``). The output is in
:file:`build/spec/out/<target>/`: :file:`summary.md`, :file:`results.tsv`,
:file:`tlc_report.xml` and the log of each run. :file:`tlc_report.xml` has the results
in the JUnit XML form, like :file:`twister_report.xml` of twister: one testcase
for each run, a failure for each unexpected result
(:file:`scripts/tla/tlc_report.py`). The cache variables ``TLC_TAGS`` and
``TLC_EXCLUDE_TAGS`` select the runs of all targets by their tags. A run with
another result or other counts fails the target. The targets run each time,
because TLC writes no file that CMake can compare. They are local runs, not
evidence: the evidence runs go through probatrix (:ref:`tla-lab-host`).
The run targets need the pinned jar.

The configure step also writes the runner :file:`build/spec/tlc`
(:file:`scripts/tla/tlc.py` with the jar, Java and Python of the configure
step). It runs the runs of one model, all of them or some configs, through
:file:`run_tlc.sh`:

.. code-block:: console

   build/spec/tlc --list                     # the models
   build/spec/tlc --list MCKSem              # the configs of MCKSem
   build/spec/tlc MCKSem                     # the runs of MCKSem (see below)
   build/spec/tlc MCKSem --config poll --config two_sems
   build/spec/tlc MCTimeout --config dlist_sens_e2   # a sensitivity run
   build/spec/tlc MCTimeout --tag sensitivity        # all of them
   build/spec/tlc MCScheduler --exclude-tag slow     # without the long runs
   build/spec/tlc -p MCKSem --config default        # with the progress
   build/spec/tlc --list-tags                        # the tags

``--config`` takes each config of the model, also of a sensitivity run: it
runs with its expected result. ``--tag`` and ``--exclude-tag`` filter the runs
of the model (not with ``--config``); ``--tag sensitivity`` selects the
sensitivity runs (:ref:`tla-sensitivity-runs`). ``--progress`` (``-p``) prints the
progress of each run while TLC runs: the start, the initial states, about once
a minute the distinct states (with the percent of the recorded states of the
run, so a pass run ends at about 100 %), a violation and the end. The run
targets print the progress too (cache variable ``TLC_PROGRESS``, default
``ON``). On a terminal, the output has colors: each run has its label in its
own color, so the lines of runs that run at the same time stay apart;
``completed`` and ``as expected`` are green, a violation is yellow, and
``UNEXPECTED`` is red. ``--disable-colors``, ``NO_COLOR`` or
``TLC_COLOR=never`` (:file:`run_tlc.sh` and the cache variable of the targets)
turn them off. The log files and :file:`results.tsv` have no colors. Each label
and each result line starts with the number of the start of the run,
``[2/5]``: with more than one process, the runs with the most recorded states
start first. At the end, :file:`run_tlc.sh` prints one total line (``5 of 5 runs
as expected``, or the unexpected runs). The output is in
:file:`build/spec/out/<model>/`. The runner completes the models, the tags, and
after ``--config`` the configs of the model (each config file has a run:
:file:`mc_runs.py` checks it). Load the completion in the shell, with
:file:`build/spec` on ``PATH`` or as an alias ``tlc``:

.. code-block:: console

   source <(build/spec/tlc --completion zsh)    # or bash

.. _tla-running-tlc:

Running TLC
-----------

TLC needs Java 11 or later and :file:`tla2tools.jar` v1.8.0, the pre-release
build of 2026-10-20 (rev ``d2e1472``). The run script stops if the hash of
the jar is not the hash in :file:`scripts/tla/tla2tools.sha256`.

The pre-release is a rolling release: each new build replaces the jar at
the download URL of the tag ``v1.8.0``. Keep a copy of the pinned jar
(the archive: :file:`scripts/tla/TOOLS.rst`). A later download has a different
hash, and the run script refuses it. The
version 1.8.0 has the REPL (``java -cp tla2tools.jar tlc2.REPL``), the
parameters of an action in the steps of a trace (``Take(t1)``), and the
name of a violated temporal property. These features are the reasons
for the pin (2026-10-22). The results of the runs without the tag ``sensitivity``
are the same as with v1.7.4.

TLC 1.8.0 can send usage statistics. Without the file
:file:`~/.tlaplus/esc.txt`, each run looks up a host name in DNS, and sends
statistics if the name resolves. The line ``NO_STATISTICS`` in this file
stops the lookup.

.. code-block:: console

   export TLA2TOOLS=/path/to/tla2tools.jar
   scripts/tla/run_tlc.sh              # all runs, not the sensitivity runs
   scripts/tla/run_tlc.sh MCWaitQueue  # the runs of one model
   TLC_FOLDER=kernel/sem scripts/tla/run_tlc.sh   # the runs of one folder
   TLC_SUITE=selftest scripts/tla/run_tlc.sh      # the selftest of TLC
   scripts/tla/run_tlc.sh MCScheduler:small_sens_t2   # one sensitivity run
   TLC_TAGS=sensitivity scripts/tla/run_tlc.sh    # all sensitivity runs
   TLC_EXCLUDE_TAGS=slow scripts/tla/run_tlc.sh   # without the long runs
   TLC_PROGRESS=1 scripts/tla/run_tlc.sh MCKSem   # with the progress
   scripts/tla/mc_runs.py check spec/tla/verification/mc   # check the files
   python3 scripts/tla/kconfig_coverage.py  # Kconfig coverage (doc Python)

Locally, :file:`run_tlc.sh` runs one TLC process at a time, with one worker.
The tag ``slow`` marks the 10 runs (not sensitivity runs) that take more
than about one minute (2026-11-06, 3 processes on a host with 6 cores:
78 s to 25 min each, together 96 % of the 100 min of all runs). The other 63
runs take less than one minute each. ``TLC_EXCLUDE_TAGS=slow`` leaves the
slow runs out; on a small host, run them on the lab host. The sensitivity
runs have no tag yet: they run only on request.

The files mc.yaml
-----------------

The runs and their expected results are in the files :file:`mc.yaml`: one file in
each folder below :doc:`verification/mc/ </verification/mc/README>` that has models. The full list is the
set of all these files. The format is :file:`scripts/schemas/tla/mc-schema.yaml`,
and :file:`scripts/tla/mc_runs.py` reads the files and checks them against it. An
editor with the YAML language server validates and completes a file with its
first comment line. The key of a run is ``<module>:<config>``. A run has the
expected result (``expect``: ``pass``, ``fail`` with ``violates``, ``probes``
or ``no-states``) and can have the recorded counts ``states`` and ``depth`` (a
different count fails the run), ``trace`` and ``lasso`` (the error trace),
``heap`` (the Java heap of the run), ``repeat`` (run more than once, each run
must give the same counts) and ``tags`` (names that select or leave out runs).
Each pass run has recorded counts. After a change of a model that changes a
count, record the new count in the same commit and give the reason in the
commit message.

.. _tla-sensitivity-runs:

The sensitivity runs
--------------------

The sensitivity runs are the runs with the tag ``sensitivity`` in the same
files (2026-10-30, recommendation 5 of the method review). Each such run
changes only bounds of its base run (the key ``base``, required with the
tag) and checks the same properties. ``sensitivity`` is an opt-in tag
(``OPT_IN`` in :file:`scripts/tla/mc_runs.py`): a selection without it leaves
these runs out. ``TLC_TAGS=sensitivity`` (:file:`run_tlc.sh` and the cache
variable of the targets), ``--tag sensitivity`` (the runner) or the key
``tags`` of a probatrix experiment selects them; an argument
``<module>:<config>`` of :file:`run_tlc.sh` and ``--config`` of the runner select
one of them. The other tags work with them as with all runs, for example
``TLC_TAGS=sensitivity TLC_EXCLUDE_TAGS=slow``. The configuration
``<base>_sens_<axis>`` changes one bound of :file:`configs/<module>_<base>.cfg`:

.. code-block:: none

   t2, t4, t5  2, 4 or 5 threads (t2: the lower check)
   o1, o2, o3  1, 2 or 3 objects
   pc, pm      the other priority set (ZPriosCoop, ZPriosMixed)
   pw          the wide priority set ZPriosWide (-2, -1, 0, 1)
   p2, p4      2 or 4 priorities (MCWaitQueue)
   e2, e4, e5  2, 4 or 5 entries (MCTimeout)
   t4o1        4 threads and 1 object
   _sym        the symmetry set SymThreadsObjs (safety only, no MCJoin)

The expected result is the result of the base. Exceptions: the witness
size checks, where the comment of the ``.cfg`` file gives the reason;
``small_sens_pc``, ``small_sens_pw`` and ``p7_rules_sens_pw`` do not check
:tla:def:`Inv_RunRuleHolds <MCScheduler!Inv_RunRuleHolds>` (as ``coop`` and ``p7_rules_coop``: with two
cooperative priorities and ``k_thread_abort()`` it fails through finding
P7-c). In each file, the sensitivity runs are in the order of their
estimated time, cheap first.

Measured times (lab host, 2026-10-30, commit ``7ac0a35`` of the branch
``tkaestner/tla-scope``, one worker for each TLC process, up to 6
processes at a time): the 59 runs that gave a verdict took about 50 hours
of process time in total, and the job took about 20 hours. The longest
run, ``small_pendsv_sens_t4``, took 16.4 hours. ``join_sens_t4`` gave no
verdict in 19.5 hours (decision D20 removes it). ``p7_rules_sens_t4_sym``
did not run. Its estimate is 9M to 18M states and 5 to 10 hours. The
argument for each bound is in the workspace notes
(:file:`tla/small-scope.md`).

.. _tla-kconfig-coverage:

The Kconfig coverage
--------------------

The rule is in :external+formal:doc:`design/kconfig`.
:file:`kconfig.yaml` gives the relevant values of each symbol
(format: :file:`scripts/schemas/tla/kconfig-schema.yaml`, reader:
:file:`scripts/tla/kconfig_map.py`): for each value the TLA+ values of the
library constants that check it, or a reason. For example:

.. code-block:: yaml

   CONFIG_USE_SWITCH:
     modules: [CortexM, Scheduler]
     kind: behavior
     values:
       y: {UseSwitch: "TRUE"}
       n: {UseSwitch: "FALSE"}
   CONFIG_TIMEOUT_BACKEND_WHEEL:
     ...
     values:
       y:
         not-checked: Not in the model yet ...

A value with more than one constant needs all of them in a configuration
(:kconfig:option:`CONFIG_TIMEOUT_HEAP_MAX_ENTRIES`: ``HeapCapacity`` and ``Backend``). The
TLA+ values are YAML strings, so ``"TRUE"`` and a TLA+ string such as
``'"DLIST"'`` need quotes. :file:`scripts/tla/kconfig_coverage.py` reads the
tags, :file:`kconfig.yaml`, the runs of the :file:`mc.yaml` files and the ``.cfg`` files,
and reports each value with the model runs that check it, and each tagged
property with its runs. A gap (a value without a run and without a reason, a
symbol without an entry, a property that no run checks) gives the exit
status 1. A tag on a definition that is not a property (no ``@kind`` of a
property, for example :external+formal:tla:def:`CortexM!ClockCanFire` with the SysTick assumption
of use) is a scope statement: the script lists it, but it is not a gap. The
script finds a library constant by its name in the ``INSTANCE ... WITH``
substitutions of the model. It needs the Python of the doc build
(``pygments``). :kconfig:option:`CONFIG_USE_SWITCH`: the configurations of
:tla:mod:`verification/mc/kernel/scheduler/MCScheduler <MCScheduler>` without a suffix have
``y``, those with the suffix ``_pendsv`` have ``n``. The large runs
(``default``, ``coop``, ``p7_rules*``, ``smp*``) have only ``y``. ``n`` has
the small run ``small_pendsv`` and the P7 runs.
