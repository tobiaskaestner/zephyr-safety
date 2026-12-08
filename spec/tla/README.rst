..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

The TLA+ library (``spec/tla``)
###############################

This directory holds the formal design model of the Zephyr kernel objects
(semaphore, queue, message queue, stack, memory slab, events, condition
variable, mutex, and more later). The model is written in TLA+ and checked
with TLC.

The design of the library (its purpose, decisions, entities, module
structure and conventions) and the glossary are chapters of the Zephyr
Kernel Formal Design Specification (``doc/specification/formal-design``:
:doc:`/design/index`, :doc:`/glossary`). The pages below show the modules
of each folder. The document collects each ``README.rst`` of ``kernel/``,
``arch/`` and ``lib/`` from this tree, as Zephyr collects the documentation
of its boards and samples. The pages of ``verification/`` (the checks) are
in the Formal Verification Report
(``doc/verification/formal-verification-report``:
:external+formalreport:doc:`index`).

.. toctree::
   :maxdepth: 2

   kernel/README
   arch/README
   lib/README

Layout
------

.. code-block:: none

   spec/tla/
     README.rst        this page; each folder of the spec and of
                       verification/ has one (the page of the folder)
     kernel/           the modules of the kernel (the folder kernel/ of
                       Zephyr): Scheduler, WaitQueue, Timeout, Waitable and
                       one module for each kernel object (KSem)
     arch/             the architectures, one folder each
       arm/            CortexM: the CPU, the interrupt lock and the context
                       switch of ARMv7-M and ARMv8-M Mainline
     lib/              Apalache (a copy of the standard module, for TLC)
     verification/     the checks of the spec, one folder for each method
       mc/             model checking with TLC: kconfig.yaml (the Kconfig
                       values of the model configurations); below it the
                       same folders as above, as in tests/ of Zephyr:
                       kernel/sem/, kernel/scheduler/, kernel/timeout/,
                       kernel/waitqueue/, arch/arm/. Each folder has the
                       model of one module, its example test, configs/
                       (the .cfg files) and mc.yaml (the runs and their
                       expected results, as testcase.yaml in Zephyr)
       trace/          the trace check of the code: the trace spec, the
                       schema of the trace records, the recorded traces and
                       expected.txt
       apalache/       modules for Apalache, expected.txt (research)
       c-functions.json  the hashes of the tagged C functions at the pin

   scripts/tla/        the tools: run_tlc.sh, mc_runs.py (the reader of
                       mc.yaml), run_apalache.sh, check_traces.py,
                       gen_ksem_tests.py, kconfig_coverage.py,
                       kconfig_snapshot.py, ksem_trace_mutants.py,
                       c_function_hashes.py, uses_graph_diff.py,
                       tlc.py (the runner), tlc_report.py, kconfig_map.py
                       (the reader of kconfig.yaml), the
                       pins tla2tools.sha256 and
                       apalache.sha256, TOOLS.rst
     selftest/         known-answer models for TLC, mc.yaml (the check
                       of the tools, not of the spec)
     unitmap/          copies of the generator scripts of the unit map

   scripts/schemas/tla/mc-schema.yaml, kconfig-schema.yaml
                       the formats of mc.yaml and kconfig.yaml

   cmake/modules/      the CMake modules of verification/ (tool check,
                       tla_sany()), cmake/util/run_sany.cmake

   doc/specification/formal-design/
                       the formal design document: the design of the
                       library (design/), the glossary, the methodology
   doc/verification/formal-verification-report/
                       the formal verification report: the pages of
                       verification/, the counterexample diagrams

   tests/kernel/unit/sem/gen/
                       the recorded TLC behaviors of the generated sem tests
                       (scripts/tla/gen_ksem_tests.py)
