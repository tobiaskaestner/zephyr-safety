Cross-Reference Test
====================

Smoke test for the cross-document reference channels. Each bullet exercises one
channel into one peer document and must render as a link. The page named by
``xref_smoketest:`` in ``doc/documents.yaml`` is checked by ``doc-check``; the
others are for inspection. A document never links to itself here: Sphinx gives
a document no inventory or needs import of its own.

Intersphinx — other Sphinx documents
------------------------------------

* Safety Committee: :external+committee:doc:`index`
* Requirements: :external+req:doc:`index`
* Test Specification: :external+testspec:doc:`index`

Intersphinx — StrictDoc labels in the Safety Committee document
---------------------------------------------------------------

The assessment links to the committee items with plain ``:ref:``.

* Functional Safety Management Plan item: :ref:`FSM_PLAN_031`

External needs — sphinx-needs imports
-------------------------------------

* Requirements: :need:`ZEP-SRS-20-6`
