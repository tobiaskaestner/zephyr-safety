..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

Module structure
================

.. code-block:: none

   arch/arm/CortexM   CPUs, ISR actors, interrupt lock, context switch
     |                (two variants), clock events; IPIs, lock owners
     |                (fine grain)
     |
   kernel/Scheduler   thread state, priorities, current thread, swap result,
     |                panic, ready set, run queue order, cache; Abort,
     |                SetPrio, Resume
   kernel/WaitQueue   pendedOn, stamps, Before, Best, Ordered; Add, Remove
     |
   kernel/Timeout     timeout entries, the expiry event, the insertion cost
     |
   kernel/Waitable    template: Take, Give, Flush, ResumeOp, the common
     |                properties
   kernel/KSem, kernel/KQueue, ...   the resource of each object, its
                                     parameters, its own properties

.. list-table::
   :header-rows: 1
   :widths: 18 32 30 20

   * - Module
     - Owns (variables)
     - Provides
     - Does not know
   * - ``CortexM``
     - ``irqNest``, ``pendsv``; the constants ``CPUS``, ``Isrs``,
       ``IsrCpu``, ``UseSwitch``. Fine grain: lock owners, IPI flags
     - ``InIsr(a)``, ``Locked``, ``Key``, ``KeyUnlocked``, ``IrqCanRun``,
       ``IrqLock``, ``IrqUnlock``, ``SwitchAtOnce``, ``RequestPendSV``,
       ``SwitchPending``, ``PendSVRuns``, ``ClockCanFire``
     - threads states, objects, priorities, the cache
   * - ``Scheduler``
     - ``tstate``, ``prio``, ``cur``, ``swapRet``, ``swapData``, ``panic``,
       ``rqStamp``, ``preemptOk``, ``readySince`` (a history variable of the
       property part)
     - the contract operators, the selection rule ``Choices``, ``ThreadTimeout``,
       ``Abort``, ``SetPrio``, ``Resume``, ``Preempt``, the ISR guard,
       fairness
     - resources, requests
   * - ``WaitQueue``
     - ``pendedOn``, ``stamp``
     - ``Before``, ``Best``, ``Ordered``, ``Add``, ``Remove``
     - resources, requests
   * - ``Timeout``
     - timeout entries, the step counter of the insertion
     - the expiry event, ``Insert``, ``Cancel``
     - objects
   * - ``Waitable``
     - ``req`` (the request of each waiter)
     - ``Take``, ``Give``, ``Flush``, ``ResumeOp``, the common properties
     - other object types
   * - Object module
     - the resource ``r``
     - the parameter operators, the object properties
     - scheduler internals

``CortexM`` is the contract below ``kernel/sched.c`` (roadmap, "Method
decision 2026-10-28"). It is an assumption module: it states only what
``sched.c`` relies on, and each item that rests on the architecture code or
on a document has the tag ``@assumption`` with that location. The fakes of
the ``arch_*`` functions and later the trace validation check these items, not
a proof. ``Scheduler`` instantiates ``CortexM`` (``PF``), ``WaitQueue``
and ``Timeout`` (entries: the threads), so a module that uses ``Scheduler``
declares the variables of all four. The constants ``CPUS``, ``Isrs``,
``IsrCpu``, ``MaxIrqNest`` and ``UseSwitch`` belong to ``CortexM``.
``Scheduler`` declares them only to pass them on (an ``INSTANCE`` needs
them).

The outer interrupt lock is a state of the CPU, not of the thread. This is
correct only if no thread switches while it holds the lock, which the API
documentation of ``irq_lock()`` forbids. The action property
``Scheduler!NoSwitchWhileLocked`` states this assumption of use, and the
runs ``pend_locked`` and ``pend_locked_pendsv`` (``expect: outside-aou``)
violate it.

``pendedOn`` is one function over all threads and all objects of all types.
The mutex chain walk reads the wait state of other threads, and an abort or
a priority change acts on a waiter in any wait queue.
