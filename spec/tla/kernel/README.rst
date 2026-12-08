.. The page of the folder spec/tla/kernel in the formal design document
   (listed by spec/tla/README.rst). The document copies this file with external_content
   (doc/specification/formal-design/conf.py), as Zephyr collects the
   documentation of the boards and samples from the tree.

The kernel modules (``spec/tla/kernel``)
========================================

This folder has the modules of the kernel, with the names of the folder
``kernel/`` of Zephyr: the wait queue, the timeouts, the scheduler contract,
the template :tla:mod:`Waitable` and one contract module for each kernel object.
Today the only object module is :tla:mod:`KSem`.

The page of each module:

.. toctree::
   :maxdepth: 1

   doc/WaitQueue
   doc/Timeout
   doc/Scheduler
   doc/Waitable
   doc/KSem
