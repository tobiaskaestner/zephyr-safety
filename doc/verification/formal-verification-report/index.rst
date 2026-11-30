Formal Verification Report
##########################

This document gives the evidence of the checks of the formal design. The
Zephyr Kernel Formal Design Specification (:external+formal:doc:`index`)
holds the TLA+ model of the kernel and its properties. This report holds what
the checks of the model found. It is to the formal design what the Test
Report is to the Test Specification.

The document has these parts:

- The checks: the tool check and the parse check, model checking with TLC,
  the trace check of the unit tests, the Apalache checks and the drift
  checks of the code links. Their pages are the files ``README.rst`` of
  ``spec/tla/verification`` of the safety repository.
- The models: one page for each folder of ``spec/tla/verification/mc``,
  with the models of a module of the formal design, their TLC runs and the
  results of a TLC run, with the trace of each violation.
- The counterexample diagrams: the findings of the model as timing
  diagrams.

.. note::

   The results are those of one TLC run, the output folder that the build
   gets with ``SAFETY_TLC_OUT``. A run that this output does not have is
   shown as "not run". The trace check and the Apalache checks have no
   results in this document yet.

.. toctree::
   :maxdepth: 2
   :caption: Contents

   verification/README
   counterexample-diagrams

.. toctree::
   :maxdepth: 2
   :caption: The models

   verification/mc/kernel/waitqueue/README
   verification/mc/kernel/timeout/README
   verification/mc/kernel/scheduler/README
   verification/mc/kernel/sem/README
   verification/mc/arch/arm/README

.. toctree::
   :caption: Cross-reference test
   :maxdepth: 1

   xref-test
