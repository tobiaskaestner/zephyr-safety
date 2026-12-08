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
   * - :tla:mod:`CortexM`
     - ``irqNest``, ``pendsv``; the constants ``CPUS``, ``Isrs``,
       ``IsrCpu``, ``UseSwitch``. Fine grain: lock owners, IPI flags
     - :tla:def:`InIsr(a) <CortexM!InIsr>`, :tla:def:`Locked <CortexM!Locked>`, :tla:def:`Key <CortexM!Key>`, :tla:def:`KeyUnlocked <CortexM!KeyUnlocked>`, :tla:def:`IrqCanRun <CortexM!IrqCanRun>`,
       :tla:def:`IrqLock <CortexM!IrqLock>`, :tla:def:`IrqUnlock <CortexM!IrqUnlock>`, :tla:def:`SwitchAtOnce <CortexM!SwitchAtOnce>`, :tla:def:`RequestPendSV <CortexM!RequestPendSV>`,
       :tla:def:`SwitchPending <CortexM!SwitchPending>`, :tla:def:`PendSVRuns <CortexM!PendSVRuns>`, :tla:def:`ClockCanFire <CortexM!ClockCanFire>`
     - threads states, objects, priorities, the cache
   * - :tla:mod:`Scheduler`
     - ``tstate``, ``prio``, ``cur``, ``swapRet``, ``swapData``, ``panic``,
       ``rqStamp``, ``preemptOk``, ``readySince`` (a history variable of the
       property part)
     - the contract operators, the selection rule :tla:def:`Choices <Scheduler!Choices>`, :tla:def:`ThreadTimeout <Scheduler!ThreadTimeout>`,
       :tla:def:`Abort <Scheduler!Abort>`, :tla:def:`SetPrio <Scheduler!SetPrio>`, :tla:def:`Resume <Scheduler!Resume>`, :tla:def:`Preempt <Scheduler!Preempt>`, the ISR guard,
       fairness
     - resources, requests
   * - :tla:mod:`WaitQueue`
     - ``pendedOn``, ``stamp``
     - :tla:def:`Before <WaitQueue!Before>`, :tla:def:`Best <WaitQueue!Best>`, :tla:def:`Ordered <WaitQueue!Ordered>`, :tla:def:`Add <WaitQueue!Add>`, :tla:def:`Remove <WaitQueue!Remove>`
     - resources, requests
   * - :tla:mod:`Timeout`
     - timeout entries, the step counter of the insertion
     - the expiry event, :tla:def:`Insert <Timeout!Insert>`, :tla:def:`Cancel <Timeout!Cancel>`
     - objects
   * - :tla:mod:`Waitable`
     - ``req`` (the request of each waiter)
     - ``Take``, ``Give``, :tla:def:`Flush <Waitable!Flush>`, :tla:def:`ResumeOp <Waitable!ResumeOp>`, the common properties
     - other object types
   * - Object module
     - the resource ``r``
     - the parameter operators, the object properties
     - scheduler internals

:tla:mod:`CortexM` is the contract below ``kernel/sched.c`` (roadmap, "Method
decision 2026-10-28"). It is an assumption module: it states only what
``sched.c`` relies on, and each item that rests on the architecture code or
on a document has the tag ``@assumption`` with that location. The fakes of
the ``arch_*`` functions and later the trace validation check these items, not
a proof. :tla:mod:`Scheduler` instantiates :tla:mod:`CortexM` (:tla:def:`PF <Scheduler!PF>`), :tla:mod:`WaitQueue`
and :tla:mod:`Timeout` (entries: the threads), so a module that uses :tla:mod:`Scheduler`
declares the variables of all four. The constants ``CPUS``, ``Isrs``,
``IsrCpu``, ``MaxIrqNest`` and ``UseSwitch`` belong to :tla:mod:`CortexM`.
:tla:mod:`Scheduler` declares them only to pass them on (an ``INSTANCE`` needs
them).

The outer interrupt lock is a state of the CPU, not of the thread. This is
correct only if no thread switches while it holds the lock, which the API
documentation of ``irq_lock()`` forbids. The action property
:tla:def:`Scheduler!NoSwitchWhileLocked` states this assumption of use, and the
runs ``pend_locked`` and ``pend_locked_pendsv`` (``expect: outside-aou``)
violate it.

``pendedOn`` is one function over all threads and all objects of all types.
The mutex chain walk reads the wait state of other threads, and an abort or
a priority change acts on a waiter in any wait queue.
