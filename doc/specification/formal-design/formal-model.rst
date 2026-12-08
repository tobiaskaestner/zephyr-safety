Formal Design Model
===================

The design of the kernel objects is also a formal model in TLA+, the library
in ``spec/tla`` of the safety repository. Each folder of the library has a
page with its modules; the page :doc:`properties` lists the model
properties.

.. toctree::
   :maxdepth: 3
   :caption: The folders of the library

   README

.. toctree::
   :maxdepth: 1
   :caption: The properties of the model

   properties

The model is work in progress. The folders are the kernel
(``spec/tla/kernel``: the scheduler, the wait queue, the timeouts, the
template :tla:mod:`Waitable` and the contract modules of the kernel objects), the
architectures (``spec/tla/arch``) and the helper modules (``spec/tla/lib``).
Today the only object module is :tla:mod:`KSem`. The page of a folder is its file
``README.rst``. The document collects these files from the tree, as Zephyr
collects the documentation of its boards and samples. The page of
``spec/tla`` lists the others.

The chapter :doc:`design/index` gives the decisions, the entities and the
conventions of the model. The TLC model checker examines the model:
``scripts/tla/run_tlc.sh`` runs each model and compares the result with the
expected result in the files ``mc.yaml`` below
``spec/tla/verification/mc/``. The checks and their evidence are in the
Formal Verification Report (:external+formalreport:doc:`index`).
