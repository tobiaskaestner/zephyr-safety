.. Copyright (c) 2026 inovex GmbH
.. SPDX-License-Identifier: Apache-2.0

probatrix
=========

``probatrix`` is the Python package behind the study tools of the safety
repository. It has a generic core and the kinds of study. Each kind is a
sub-package; it comes with the content that it runs.

Folders
-------

``core/``
   The generic engine: Project and design roots, the Kind interface, design
   files and schemas, builds, checks, seals, runs, campaigns and the
   loading of a built instance. It imports no kind.

Run the tests
-------------

Run this command in the root of the repository:

.. code-block:: console

   pytest scripts/probatrix

The folder ``core/tests/`` holds the tests.
