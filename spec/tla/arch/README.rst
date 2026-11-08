.. The page of the folder spec/tla/arch in the formal design document
   (listed by spec/tla/README.rst). The document copies this file with external_content
   (doc/specification/formal-design/conf.py).

The architectures (``spec/tla/arch``)
=====================================

This folder has one folder for each architecture, with the names of the
folder ``arch/`` of Zephyr. The module of an architecture is an assumption
module: it states only what the kernel relies on. Today the only
architecture is Arm Cortex-M.

.. toctree::
   :maxdepth: 1

   arm/README
