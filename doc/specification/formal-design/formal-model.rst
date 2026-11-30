Formal Design Model
===================

The design of the kernel objects is also a formal model in TLA+. The model
is in ``spec/tla`` of the safety repository. The TLC model checker examines
it: ``scripts/tla/run_tlc.sh`` runs each model and compares the result
with the expected result in the files ``mc.yaml`` below
``spec/tla/verification/mc/``. The chapter :doc:`design/index` gives the
decisions, the entities and the conventions of the model. The checks and
their evidence are in the Formal Verification Report
(:external+formalreport:doc:`index`).

The model is work in progress. Each folder of the library has a page with
its modules: the kernel (``spec/tla/kernel``: the scheduler, the wait queue,
the timeouts, the template ``Waitable`` and the contract modules of the
kernel objects), the architectures (``spec/tla/arch``) and the helper
modules (``spec/tla/lib``). Today
the only object module is ``KSem``. The page of a folder is its file
``README.rst``. The document collects these files from the tree, as Zephyr
collects the documentation of its boards and samples. The page of
``spec/tla`` lists the others.

The model has two parts. The operators are the behavior part: they
follow the C code, also where the code is surprising. The properties with a
``@source`` tag are the property part: each one states a requirement or a
documented rule, written from that source and not from the code. A property
of the property part that fails on the model is a design finding. Its
run in the ``mc.yaml`` of the model expects the failure and names the
finding.

Each property with an ``@expresses`` or ``@source`` tag, or with the kind
``invariant``, ``action-property``, ``liveness`` or ``probe``, is a need of
the type "Model Property". A requirement that a property expresses or comes
from lists the property as "Expressed by". The column "Source" gives the
``@source`` tags.

.. needtable::
   :types: prop
   :columns: id, title, kind, expected, tla_source as "Source", tla_module as "Module"
   :style: table

.. toctree::
   :maxdepth: 3
   :caption: The folders of the library

   README
