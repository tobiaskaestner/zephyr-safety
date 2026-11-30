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
- The counterexample diagrams: the findings of the model as timing
  diagrams.

.. note::

   The results of the runs are not part of this document yet. Today the
   expected result of each run is in the files ``mc.yaml``; the results of a
   run are in its output folder (``results.tsv``).

.. toctree::
   :maxdepth: 2
   :caption: Contents

   verification/README
   counterexample-diagrams

.. toctree::
   :caption: Cross-reference test
   :maxdepth: 1

   xref-test
