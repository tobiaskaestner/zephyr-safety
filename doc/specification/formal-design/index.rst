Zephyr Kernel Formal Design Specification
#########################################

.. note::

   Status: the methodology is draft 4. It applies the decisions D1 to D37
   of 2026-10-30 and 2026-10-31 to the text. The specs do not follow all
   of it yet. See its appendix :doc:`methodology/appendix-decisions`.

This document gives the formal design of the Zephyr kernel in the safety
scope. The design is a library of TLA+ modules in ``spec/tla`` of the safety
repository. The TLC model checker examines the modules.

The document has these parts:

- The formal design model: the modules of the TLA+ library and one need for
  each model property. Its pages are the files ``README.rst`` of the folders
  of ``spec/tla``.
- The design of the library: the design note of the TLA+ library (purpose,
  decisions, entities, module structure, grain, conventions, Kconfig).
- The glossary: the words of the method, one meaning each.
- The methodology: the words of the method, the pieces of the specification,
  their relations and the evidence. Its appendices are the history of the
  drafts and the decisions of the user on the two reviews of the method,
  which draft 4 applies.

The evidence of the checks of the model (TLC, the trace check, Apalache, the
counterexample diagrams of the findings) is in the Formal Verification
Report (:external+formalreport:doc:`index`).

.. toctree::
   :maxdepth: 2
   :caption: Contents

   formal-model
   design/index
   glossary
   methodology/index

.. toctree::
   :caption: Cross-reference test
   :maxdepth: 1

   xref-test
