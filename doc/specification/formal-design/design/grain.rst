..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

Coarse and fine grain
=====================

The grain of a module is how much code one step of the module is (decided
on 2026-10-30; it replaces "level 1" and "level 2" of 2026-10-26).

**Coarse grain.** One action is one critical section under the object
lock. This is correct on one CPU, because each spinlock also locks the
interrupts: no other code runs between the first read and the last write
of the step. It is not correct on SMP. For example, ``k_sem_give()`` holds
the object lock and takes ``_sched_spinlock`` inside it, and another CPU
can see the state between the two locks. Thus a coarse module is for one
CPU by construction, not only by its configurations (safety case 1 is for
one CPU only, decision D2 of the method review). SMP needs fine modules.
Coarse grain is the grain of the trace hook and of the generated tests.

**Fine grain.** Lock acquire and lock release are separate steps. Fine
grain is necessary only for the operations that break the coarse grain.
The paper check lists them:

- ``k_condvar_wait()``: the mutex release, the pend and the relock are
  three sections.
- ``k_mutex_lock()``: the de-boost after a timeout is a second section, and
  the chain walk reads other threads without the scheduler lock.
- ``k_mutex_unlock()``: the owner checks run without the lock, and the last
  unlock has three scheduler sections.
- The timer status sync, the expiry and ``k_timer_stop()``.
- ``k_poll()`` and ``signal_poller()``.
- The msgq and stack cleanup with ``locked = true`` (lock order is the
  reverse of the other operations).
- The init of each object (no lock).

The fine grain comes with the SMP increment (roadmap step 5). Until then,
each coarse-grain action of these operations has a comment that names the
gap.

**Grain and representation are two different axes.** The grain is what one
step of the model is in the code. The representation is the data: a model
can also leave out data or keep a free choice that the code does not have
(for example, a give that wakes any waiter, in place of the head of the
wait queue). Such a model is more abstract in its representation, at the
same grain. Both kinds of model relate by refinement (``Fine => Coarse``
with a refinement mapping). In a refinement from the fine grain to the
coarse grain, the extra steps are stuttering steps of the coarse grain.
Only one step of each critical section, usually the lock release, is the
coarse-grain step.

Marking the grain:

- Coarse grain is the default. A fine module has the name
  ``<Module>_<Reason>``, where the reason says why the grain is finer (for
  example ``kernel/KCondVar.tla`` and ``kernel/KCondVar_MutexRelease.tla``,
  or ``kernel/Scheduler_SmpLocks.tla``). Its header comment states the grain
  and the reason. A fine module is a separate module, because a refinement
  check needs two specs.
- The header of each module states its grain with the tag ``@grain``
  (``@grain coarse`` or ``@grain fine``, decision D24). An action has the
  tag only where its grain differs from the grain of its module, for
  example the two-step form of the expiry in :tla:mod:`Timeout`. Today no module
  has the tag.
- Each fine module has a refinement model
  ``verification/mc/<folder>/MC<Object>Refinement.tla``. It defines the
  refinement mapping and the properties ``Refines`` (the coarse-grain spec)
  and ``RefinesFair`` (the coarse-grain spec with its fairness). Its run in
  ``mc.yaml`` expects ``pass``. The fine module has its own
  probes, because a model without steps also refines the coarse-grain spec.
  The suffix is ``Refinement`` and not ``Ref``, because ``Ref`` can be read as
  "reference".
- Each object has one contract module at coarse grain. The requirements
  connect to it. Models that are more abstract in their representation, for
  example a model of the count only, are not part of the library.
