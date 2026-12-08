..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

Entities
========

The entities follow the view of the kernel "world": CPUs with an interrupt
controller, memory with kernel objects and threads, kernel code and
application code.

.. list-table::
   :header-rows: 1
   :widths: 18 47 35

   * - Entity
     - In the model
     - Not in the model
   * - CPU
     - An element of ``CPUS``. For each CPU: the current thread
       (``cur[c]``), the outer interrupt lock (``irqNest[c]``, the nested
       ``irq_lock()`` calls of the thread that runs) and a pending PendSV
       (``pendsv[c]``, ``arch_swap()`` only). At coarse grain an ISR is one
       step, so "in an ISR" is the kind of the actor, not a variable
       (:tla:mod:`CortexM`).
     - Registers, caches, the memory model, the in-ISR state as a
       variable and the ISR nesting (fine grain).
   * - Interrupt and ISR
     - An ISR is an actor that runs on a CPU while that CPU has interrupts
       unlocked (:tla:def:`CortexM!IrqCanRun`). It is not preempted by a thread.
       It calls only non-blocking operations. A pend from an ISR sets
       ``panic``, as ``z_pend_curr()`` does (``kernel/sched.c``). At first,
       at most one ISR runs on each CPU (no nesting). The exit of an ISR is
       a reschedule point.
     - Interrupt priorities, nesting (later, for the timer findings),
       zero-latency interrupts (they must not call the kernel).
   * - Context switch
     - Two variants (``CortexM!UseSwitch``, ``CONFIG_USE_SWITCH``). With
       ``CONFIG_USE_SWITCH`` the selection is in the step of the
       reschedule point. With ``arch_swap()`` the step sets PendSV pending,
       and the step :tla:def:`PendSV <Scheduler!PendSV>` selects later. ISRs can run in the gap. On
       one CPU both variants switch to the cache ``_kernel.ready_q.cache``.
     - The register save and restore, the FPU, the stack switch.
   * - Thread
     - The priority (``prio[t]``, the ``base.prio`` of the code; the mutex
       keeps the original priority), the state (ready, pending, dead; a
       running thread is a ready thread that is ``cur[c]`` of a CPU;
       suspended comes with ``k_thread_suspend()``), the object that it waits on
       (``pendedOn[t]``), the result of its last wait (``swapRet[t]``,
       ``swapData[t]``).
     - Stacks, the thread entry function.
   * - Scheduler
     - The ready set, the run queue order (``rqStamp``) and the cache of
       ``update_cache()`` on one CPU (``preemptOk``), cooperative threads,
       the reschedule points.
     - The data structures of the ready queue (``CONFIG_SCHED_*``: all
       three give the same order), the run queue and the cache on SMP (the
       model selects any thread of the highest priority), time slices,
       ``k_yield()``, ``k_sched_lock()``, meta-IRQ threads, CPU masks.
   * - Wait queue
     - One set of waiters for each object, with priorities and stamps (see
       :ref:`tla-wait-queue`).
     - The list and tree code (``sys_dlist``, ``rbtree``). The unit tests
       of that code cover it.
   * - Spinlock
     - Coarse grain: implicit, each action is one critical section. Fine grain: an
       owner CPU for each lock (see :doc:`/design/grain`).
     - Ticket order, spinning.
   * - Timeout
     - An entry for each thread that waits with a finite timeout. The
       expiry is an environment event. The insertion has a step counter.
     - Ticks, the clock driver.
   * - Object state
     - The resource of the object (count, items, owner, free blocks, event
       bits), with data as IDs.
     - Bytes, buffers, alignment.
   * - Memory pools
     - A resource, like a semaphore count (allocation can fail).
     - The allocator algorithms.
   * - Kconfig
     - Constants. Each twister scenario of a unit test app has a model
       configuration with the same options (see :doc:`/design/kconfig`).
     -
