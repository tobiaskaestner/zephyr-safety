.. Copyright (c) 2026 inovex GmbH
.. SPDX-License-Identifier: Apache-2.0

CBMC check of k_sem against KSem
################################

**Status: the predicate has no review yet.** The predicates in
``tests/kernel/unit/common/include/ksem_step_pred.h`` are a hand translation
of the actions ``Give`` and ``Take`` of ``spec/tla/kernel/KSem.tla``. A
result of this check is evidence only if a person reviewed each conjunct
against the action, at the content of the run (decision D38, methodology
section 9.3.1). A review by an agent does not count. The review record is
``review.yaml`` in this folder. It has no entry yet, so no run is evidence.

An entry binds the reviewer to the git blob ids of six files: the predicate,
the harness, ``KSem.tla``, ``Waitable.tla``, ``Scheduler.tla`` and
``WaitQueue.tla`` (``Best``, the order of the waiters). The
evidence rule of the kind ``cbmc`` compares them with the files of the run.
If one id differs, the reason of the run is "the predicate is not reviewed at
this version". To add an entry, read the header of ``review.yaml``. The helper
``study.py cbmc review-hashes`` prints the blob ids. With ``--check`` it names
the file that differs from the newest entry. One comment for each conjunct
helps the review.

What the check shows
********************

CBMC examines ``z_impl_k_sem_give()`` and ``z_impl_k_sem_take()`` of the real
``kernel/sem.c`` for all inputs: each count and limit, each wait queue up to
three threads, each timeout, each result of the scheduler stubs. For each
execution, the abstract state at the lock, the abstract state at the
release and the calls must be a step of the model (the relation
*abstracts*, for one call of one thread). The harness also checks the lock
discipline that the coarse grain of KSem needs: one lock as the first call,
one release with the key of the lock as the last call, no write of the count
or the limit before the lock or after the release. The lock stub gives the
semaphore new values (another actor ran before the lock), so a read before
the lock gives a wrong count, and the predicate fails. The stubs write a call
log, one entry for each call, with the fields of ``Waitable!Call`` (fn, arg,
ret, res, thread). The field obj of the model is ``args_ok``: the lock is
``sem_lock`` (the harness wraps ``k_spin_lock()`` and ``k_spin_unlock()``,
because without CONFIG_SPIN_VALIDATE the arch stub does not see the lock),
the key is the key of the lock, the wait queue is ``&sem->wait_q``, the poll
events are ``&sem->poll_events``, and ``z_pend_curr()`` gets the timeout of
the call. The predicate compares the log with the sequence of the branch,
entry by entry (order, ``res`` = the count at the call, the arguments). The
timeout input has the full width of ``k_ticks_t``.

Only the harness checks: the lock discipline (one lock first, one release
last, no call outside the lock), no write of the count or the limit before
the lock or after the release, and the frame of ``sem->wait_q`` and
``sem->poll_events``.

A callee without a body would get a free result and no side effect.
``cmake/util/kernel_unit_cbmc_run.cmake`` gives each such function an
``assert(false)`` body (``goto-instrument --generate-function-body``), so a
reachable call fails.

The callees are stubs within the scheduler contract
(``spec/tla/kernel/Scheduler.tla``). The result holds only if the real
scheduler satisfies the contract.

Files
*****

- ``ksem_harness.c``: the stubs and the two harnesses (``harness_give``,
  ``harness_take``), with vacuity probes (``-DKSEM_REACH``).
- ``configs.txt``: the 16 configurations and, for each, the properties of the
  original ``sem.c`` that fail on purpose. ``mutants.py`` and the kind
  ``cbmc`` of probatrix read it. The build does not read it.
- ``reach.txt``: the vacuity probes of each configuration.
- ``mutants.txt``, ``mutants.py``: the 26 code mutants of ``sem.c`` (name,
  function, Zephyr commit, expected verdict) and the tool that runs them.

The build is the Zephyr build of the unit test application
``tests/kernel/unit/sem``. ``kernel_unit_cbmc()`` in
``cmake/modules/kernel_unit.cmake`` runs goto-cc, goto-instrument and cbmc as
custom commands of the default build, if ``CONFIG_KERNEL_UNIT_CBMC=y``. The
compile flags of the harness are the flags of the unit test binary: the
harness is an object library with the usage requirements of ``testbinary``,
and a compiler launcher runs goto-cc with the command line that CMake makes.
The check ``tests/kernel/unit/common/check_cbmc_flags.py`` is a step of the
build. It compares the arguments of each goto-cc run with the compile command
of ``src/test_sem.c`` in ``compile_commands.json``, and stops the build if
they differ (apart from ``SEM_C``, ``KSEM_RUNTIME_CHECKS``, ``KSEM_REACH`` and
the options of one file). CBMC runs one at a time in a build (Ninja job pool).

Variants. A setting that changes the build is a Kconfig option and a twister
scenario:

=====================================  ===========  ============
Scenario                               CONFIG_POLL  Data model
=====================================  ===========  ============
``kernel.unit.sem.cbmc.nopoll.lp64``   off          LP64
``kernel.unit.sem.cbmc.poll.lp64``     on           LP64
``kernel.unit.sem.cbmc.nopoll.ilp32``  off          ILP32 (-m32)
``kernel.unit.sem.cbmc.poll.ilp32``    on           ILP32 (-m32)
=====================================  ===========  ============

``CONFIG_KERNEL_UNIT_ILP32`` adds ``-m32`` to the compile and the link of the
build, so it applies to the unit test binary and to the CBMC compile. It needs
an x86 host with ``gcc -m32``. On another host the configure stops. The
scenarios with the tag ``ilp32`` (the two ILP32 CBMC scenarios and
``kernel.unit.sem.ilp32``, the normal unit tests in ILP32) are left out with
``twister --exclude-tag ilp32``. On an x86 host the LP64 scenarios set
``-m64``.

A setting that changes only the harness is a CBMC step of one build: give or
take (``harness_give``, ``harness_take``), with or without the runtime checks
(``KSEM_RUNTIME_CHECKS``), and with or without the vacuity probes
(``KSEM_REACH``). One build has 8 CBMC runs. The result of a run is in
``<build>/cbmc/<set>/<fn>-<rtc|nortc>[-reach]/``: ``cbmc.json``
(``--json-ui``, the result), ``cbmc.txt`` (the plain log) and ``cbmc.rc`` (the
exit status of CBMC). The set is ``original`` for the ``sem.c`` of the tree.
The build only makes results. The verdict is made in Python: the kind
``cbmc`` of probatrix compares them with ``configs.txt`` and ``reach.txt``.

The tools are CBMC and goto-cc (CBMC 6.8.0 as a Fedora package, 6.11.0 on the
lab host). Each run takes less than one second.

.. code-block:: console

   # the four scenarios; leave out the ILP32 ones on a host that is not x86
   twister -T tests/kernel/unit/sem -p unit_testing -x=ZEPHYR_MODULES=<this repo> \
     -t cbmc --exclude-tag ilp32 --build-only -j 1 -O <out>
   # one scenario, without twister
   west build -b unit_testing tests/kernel/unit/sem -d <build> -- \
     -DZEPHYR_MODULES=<this repo> -DCONFIG_KERNEL_UNIT_CBMC=y -DCONFIG_POLL=y
   # another sem.c (a mutant, or the sem.c of another tree)
   ... -DKERNEL_UNIT_CBMC_SEM_C=/path/to/sem.c

The properties that fail are in ``cbmc.json``. The expected failure is the
overflow of ``sem->count +=`` in the four give configurations without the
runtime checks. The vacuity probes (the ``-reach`` runs) must fail: each probe
of the configuration, and no other one.

Results (2026-10-30, zephyr 770fdef1567, history)
*************************************************

- Give: the 8 configurations hold, except the unsigned overflow of
  ``sem->count +=`` without the runtime checks (count above the limit,
  finding 1 of the sem findings; the predicate holds, the model also
  wraps).
- Take: the 8 configurations hold.
- Vacuity probes: each probe of the configuration fails, as it must. Some
  probes are not reachable in a configuration, because the assumption on the
  start state or CONFIG_POLL excludes them. Probes per configuration: give
  with poll and without runtime checks 9, with poll and with runtime checks 6
  (count above the limit, limit 0 and the wrap at UMax are excluded), without
  poll and without runtime checks 8, without poll and with runtime checks 5
  (also without the probe for a ready poll); take: 5 in each configuration.
- Take mutants (the mutants of the unit tests): ``take_busy_no_unlock``,
  ``take_ebusy_eagain``, ``take_pend_forever``, ``take_unlock_then_pend`` and
  ``take_count_dec_outside_lock`` fail; the mutants ``take_other_lock``,
  ``give_other_lock`` (sem.c locks another spinlock) and
  ``take_pend_other_ticks`` (z_pend_curr() gets another finite timeout) fail; ``take_isr_assert_removed`` holds (no
  CONFIG_ASSERT in the harness: the mutant is equal to the original there).
  The give mutants: see the workspace notes (cbmc/results.md, 17 of 17).

Mutants
*******

``mutants.py`` writes a changed copy of ``sem.c`` for each mutant of
``mutants.txt`` to ``<out>/src/<fn>/<name>.c``. Then it runs twister once
(build only) for the CBMC scenarios, with ``KERNEL_UNIT_CBMC_MUTANT_DIR`` set
to ``<out>/src``. The configure of each build makes one set of CBMC runs for
each copy (``<build>/cbmc/<name>/``), beside the set ``original``. So there is
one configure for each variant and not one for each mutant. A mutant is
*killed* if the set of failed properties differs from the set of the original
in at least one configuration (poll, data model, runtime checks) of its
function. It *survives* if the sets are the same. It is *not-applicable* if a
text pattern of the mutant does not match the ``sem.c`` exactly once. By
default the tool builds the LP64 and ILP32 scenarios on an x86 host and the
LP64 scenarios on another host (``--models``). A mutant that only the ILP32
configurations kill (``give_long_cmp_ilp32``) survives on another host. The
patterns match the ``sem.c`` of Zephyr v4.5.0 (``41d10b59730``) and of the
older Zephyr 770fdef1567. They write the lock expression as a token, and
``mutants.py`` gives the expression of the ``sem.c``. Of the 26 mutants in
the lab results, 25 are killed (the count of the results of 770fdef1567; the
runs on v4.5.0 are in the results tree of the lab space).
``take_isr_assert_removed`` survives. Four mutants were added in the review
of the predicate (2026-11-02 and 2026-11-04): ``give_wake_also_counts`` (the
check "UNCHANGED count" of a hand-over), ``give_resched_wrong_key`` (the key
check of the call of ``z_reschedule()``), ``take_read_before_lock`` (take
decides on a count read before the lock) and ``take_pend_ret_ignored`` (take
does not return the value of the wait). All four are killed in a local run
only; they have no lab result yet.

.. code-block:: console

   tests/kernel/unit/sem/cbmc/mutants.py
   tests/kernel/unit/sem/cbmc/mutants.py give_cap16 take_other_lock
