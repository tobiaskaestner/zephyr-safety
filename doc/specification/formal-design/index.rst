Zephyr Kernel Formal Design Specification
#########################################

.. note::

   Status: the methodology is draft 4. It applies the decisions D1 to D37
   of 2026-10-30 and 2026-10-31 to the text. The specs do not follow all
   of it yet. See the chapter :doc:`decisions`.

This document gives the formal design of the Zephyr kernel in the safety
scope. The design is a library of TLA+ modules in ``spec/tla`` of the safety
repository. The TLC model checker examines the modules.

The document has these parts:

- The methodology: the words of the method, the pieces of the specification,
  their relations and the evidence.
- The decisions of the user on the two reviews of the method. Draft 4 of
  the methodology applies them.
- The glossary: the words of the method, one meaning each.
- The design of the library: the design note of the TLA+ library (purpose,
  decisions, entities, module structure, grain, conventions, Kconfig).
- The formal design model: the modules of the TLA+ library and one need for
  each model property. Its pages are the files ``README.rst`` of the folders
  of ``spec/tla``.

The evidence of the checks of the model (TLC, the trace check, Apalache, the
counterexample diagrams of the findings) is in the Formal Verification
Report (:external+formalreport:doc:`index`).

.. toctree::
   :maxdepth: 2
   :caption: Contents

   methodology/index
   decisions
   glossary
   design/index
   formal-model

.. toctree::
   :caption: Cross-reference test
   :maxdepth: 1

   xref-test
