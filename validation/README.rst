..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

Validation
##########

This folder holds the designs of the studies that give the evidence for the
kernel units: what runs, against which pinned Zephyr tree, and what result
each hypothesis expects. The runs and their results are not in the
repository. A lab space runs the studies with ``scripts/probatrix/study.py``
and keeps the results.

.. code-block:: text

   validation/
     trees/       the pinned Zephyr trees (one west manifest for each tree)
     testing/     kind twister: the unit tests and the Zephyr tests
     formal/      kind tlaplus (kernel-spec) and kind cbmc (kernel-cbmc)
     empirical/   kind latbench: the latency benchmarks

The consistency check of k_sem
******************************

The relations of k_sem (requirements, model, code, tests) have four studies.
Together they give a pass or a fail for each relation:

.. list-table::
   :header-rows: 1

   * - Study
     - Kind
     - Experiments
     - Relation
   * - ``testing/kernel-tests/st-sem``
     - twister
     - ``ex-sem-unit``, ``ex-sem-zephyr``
     - the tests pass on the code (unit tests of ``kernel/sem.c``, and
       ``tests/kernel/semaphore``)
   * - ``formal/kernel-spec/st-design-properties``
     - tlaplus
     - ``ex-mc-expected``
     - the model satisfies its properties (TLC, each run of the
       ``mc.yaml`` files below ``spec/tla/verification/mc/``)
   * - ``formal/kernel-spec/st-code-conformance``
     - tlaplus
     - ``ex-trace-ksem``
     - the code is a behavior of the model (trace check of the recorded
       unit test traces)
   * - ``formal/kernel-cbmc/st-sem``
     - cbmc
     - ``ex-sem-step``, ``ex-sem-reach``, ``ex-sem-mutants``
     - each call of give and take is one step of the model, for all inputs
       (CBMC)

The findings and their decisions are in the consistency record of k_sem
(today in the notes of the workspace, later a page of the formal design
document).

The steps, in this order
========================

Do the steps in this order. A later step uses the result of an earlier one.
The commands run from the root of the lab space, where the repository is the
folder ``safety/``. ``TREE`` is the design tree (today ``zephyr-v4.5.0``).

1. **Commit everything.** The pre-flight check of each campaign refuses a
   repository with changes that are not committed. Only a committed state
   gives a run that can be evidence.

2. **Check the static rules (on any host).**

   - Kconfig coverage of the model configurations:
     ``python3 scripts/tla/kconfig_coverage.py`` (needs the Python of the
     doc build). Exit 0: no gap.
   - The CBMC review rule (decision D38):
     ``python3 scripts/probatrix/study.py cbmc review-hashes --check``.
     If it says "not reviewed", a person must review the predicate first
     (``tests/kernel/unit/sem/cbmc/review.yaml``, how to add an entry). Without
     a review, the CBMC runs of step 7 run, but they are not evidence.

3. **Record the traces again if the code or the harness changed.** The
   traces in ``spec/tla/verification/trace/ksem/`` are recorded from the trace scenarios of
   the unit tests on the design tree. After a change of ``kernel/sem.c``
   (a new design tree), of the trace hook or of the sem tests, record them
   again and commit them (``spec/tla/verification/trace/README.rst``). Then go back to
   step 1.

4. **Bring the lab space to the commit.** The repository of the lab space
   must be at the commit, without changes. Set up the tree once:
   ``python3 safety/scripts/probatrix/study.py trees setup TREE``.
   ``study.py lab status`` shows the lab space, its trees and its locks.

5. **Run the tests (twister).**

   .. code-block:: console

      python3 safety/scripts/probatrix/study.py twister campaign run \
          safety/validation/testing/kernel-tests/st-sem --tree TREE

6. **Run the model check and the trace check (TLC).** They do not take a
   tree: the model is the same for each tree, and the traces are committed.

   .. code-block:: console

      python3 safety/scripts/probatrix/study.py tlaplus campaign run \
          safety/validation/formal/kernel-spec/st-design-properties/ex-mc-expected
      python3 safety/scripts/probatrix/study.py tlaplus campaign run \
          safety/validation/formal/kernel-spec/st-code-conformance/ex-trace-ksem

7. **Run CBMC.**

   .. code-block:: console

      python3 safety/scripts/probatrix/study.py cbmc campaign run \
          safety/validation/formal/kernel-cbmc/st-sem --tree TREE

8. **Read the verdicts.**

   .. code-block:: console

      python3 safety/scripts/probatrix/study.py analysis show results

   Each study gives its hypotheses as *confirmed*, *wrong* or *open*. The
   check passes when all four k_sem studies have only confirmed hypotheses.
   ``--details`` gives each check, ``--explain ID`` the reason of one result.

9. **Run the same campaigns on a second tree for the drift (optional).**
   Steps 5 and 7 with ``--tree ws-up`` (upstream main). A result that differs
   from the design tree is a drift, not a failed check: write it into the
   consistency record, with the commits that cause it.

How to read a result that is not confirmed
==========================================

- **open, "no evidence run".** No run of the experiment counts for the
  current design. The role of a run follows the current design at the time
  of the analysis: a run stays evidence only if its subject files and its
  tool files (the lists ``subject`` and ``tools`` of ``experiment.yaml``) are
  equal to the files at the current commit. A change of one of these files
  (also of a comment) makes the older runs historical. Run the campaign
  again (steps 5 to 7).
- **open, CBMC.** No reviewed predicate for the content of the run (step 2).
- **wrong.** A real failure. Do not change the expectation to make it pass.
  Find the cause (the code, the model, the test or the tool) and record it
  as a finding in the consistency record, with a decision.
- **A failed run (no verdict).** The run tool stopped. Read the log of the
  run in the results folder of the experiment.
