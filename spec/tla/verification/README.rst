..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

The checks of the spec (``spec/tla/verification``)
==================================================

This folder has one folder for each method of checking the spec:

- :doc:`mc/ <mc/README>`: model checking with TLC, the models of the spec modules and their
  runs (:file:`mc.yaml`).
- :doc:`trace/ <trace/README>`: the trace check of the code (recorded runs of the unit tests).
- :doc:`apalache/ <apalache/README>`: the inductive invariants with Apalache (research).

:file:`c-functions.json` holds the hashes of the tagged C functions at the pin
(`Drift checks`_).

:file:`scripts/tla/TOOLS.rst` is the tool note: the identity of the pinned jar, its
known defects and why they do not affect the evidence, the selftest, and
the steps for a new pin.

.. toctree::
   :maxdepth: 1

   mc/README
   trace/README
   apalache/README

Tool check and parse check (CMake)
----------------------------------

:file:`verification/CMakeLists.txt` is a CMake project, as a test application
of Zephyr is. It needs no board. It loads the Zephyr CMake package only for
the module discovery (``find_package(Zephyr COMPONENTS doc)``), and adds the
:file:`cmake/modules/` folder of the safety module (``ZEPHYR_SAFETY_MODULE_DIR``)
to the CMake module path. The configure step checks that the tools exist,
and the target ``sany`` parses all modules:

.. code-block:: console

   cmake -S spec/tla/verification -B build/spec
   cmake --build build/spec --target sany

In a git worktree, west finds the checkout of the workspace, not the
worktree. The configure step then stops with a message. Give the worktree
as the module: ``-DZEPHYR_MODULES=<worktree>``.

The configure step looks for Java (a JRE), :file:`tla2tools.jar`,
``apalache-mc`` and Python 3. Each tool is required. A missing tool stops
the configure step with a message that names the tool and says how to
provide it. For the jar, the search order is the CMake variable
``TLA2TOOLS_JAR``, the environment variable ``TLA2TOOLS``, then
:file:`~/.cache/tla2tools.jar` and :file:`~/.cache/tla2tools*/tla2tools.jar`. The
jar must have TLC, SANY and the module ``Json``. In the common places, the
search takes the pinned jar (the hash of :file:`scripts/tla/tla2tools.sha256`)
if one place has it. Another jar gives a warning: SANY works with it, but
the TLC runs stop. For Apalache, the search order is ``PATH``, then
``$APALACHE_HOME/bin/apalache-mc``.

The CMake files follow the folders. :file:`verification/CMakeLists.txt` checks
the tools that all methods use and adds one folder for each method
(:doc:`mc/ <mc/README>`, :doc:`trace/ <trace/README>`, :doc:`apalache/ <apalache/README>`), each with its own :file:`CMakeLists.txt`.
The shared code is the function ``tla_sany()`` in
:file:`cmake/modules/tla.cmake`. Each call parses the modules of some folders
with a module path, and makes one target:

=================  ======================================  ===================
Target             Modules                                 Module path
=================  ======================================  ===================
``sany_spec``      ``lib/``, ``arch/arm/``, ``kernel/``    the same folders
``sany_mc``        each folder below ``verification/mc/``  the spec folders
``sany_selftest``  ``scripts/tla/selftest/``               none
``sany_trace``     ``verification/trace/``                 the spec folders
``sany_apalache``  ``verification/apalache/``              the spec folders
                                                           and two folders of
                                                           ``verification/mc/``
=================  ======================================  ===================

The target ``sany`` builds all of them (31 modules). SANY also searches the
folder of the module, so a model can import the models of its folder. The
modules of :doc:`verification/apalache/ </verification/apalache/README>` import :tla:mod:`MCScheduler` and
:tla:mod:`MCWaitQueue`, so :doc:`verification/mc/kernel/scheduler/ </verification/mc/kernel/scheduler/README>` and
:doc:`verification/mc/kernel/waitqueue/ </verification/mc/kernel/waitqueue/README>` are on their module path. Each module
has a stamp file, so a second build parses only the modules that changed. A
module is parsed again when a module of its folder or of its module path
changes: a change in :file:`kernel/` parses all modules except the selftest, and a
change in :doc:`verification/mc/kernel/sem/ </verification/mc/kernel/sem/README>` parses only that folder. A parse
error fails the target.

The default target ``all`` builds ``sany``. SANY finds syntax and level
errors only. The check does not test versions. The pins are in the
probatrix experiments (:file:`scripts/tla/tla2tools.sha256`,
:file:`scripts/tla/apalache.sha256`, :file:`scripts/tla/TOOLS.rst`).

The run targets of :doc:`mc/ <mc/README>` are on the page of the folder (:ref:`tla-run-targets`).

.. _tla-lab-host:

Running on the lab host
-----------------------

Evidence runs use the run tool of the kind ``tlaplus`` in a lab space
(``study.py tlaplus campaign run``, see :file:`scripts/tla/TOOLS.rst`, "Runs in a
lab space"). The experiments are in :file:`validation/formal/kernel-spec/`. The
tool runs :file:`scripts/tla/run_tlc.sh` with the runs that the keys ``tags``
and ``exclude_tags`` of the experiment select (none: all runs without the
tag ``sensitivity``). Each job first runs the selftest of TLC
(:file:`scripts/tla/selftest/mc.yaml`) with one worker. If the selftest fails,
no model runs. The old ssh runner :file:`scripts/tla/run_tlc_remote.py` is
removed. ``study.py import-lab`` still reads its old run folders.

The worker rule: each TLC process has one worker. The pinned jar does not
have the fix of tlaplus issue #1445: with more than one worker in one TLC
process, TLC can miss states and violations. For speed, the job runs
several TLC processes at the same time (the key ``resources`` of the
experiment: ``jobs``, default 6, at most 8). Each process has its own
``-metadir`` and its own ``java.io.tmpdir``. The rule and its reason are in
:file:`scripts/tla/TOOLS.rst`. A run with more than one worker is not
evidence. On 2026-10-29, 4 and 8 workers in one process gave the
reference counts for each pass run, but this does not show that no state
was missed.

Memory: each run has its own Java heap, the key ``heap`` of the run or of
the ``resources`` of the experiment (default ``2g``). A run starts only if
its heap fits in the memory budget (``mem_budget``, default ``20g``)
together with the heaps of the runs that run. The runs with the most
recorded states start first. Each TLC process also has 2 threads for the
garbage collection. On 2026-10-30, all runs had 2g: the peak memory of a
process was at most 2.1 GB (``MCScheduler default``, ``smp`` and
``small_b``, the runs with liveness properties), so 6 large runs at the
same time need about 13 GB of the 31 GB of the lab host. No run needs
``heap`` today. The run of all 50 runs of that day took 29 min, in place of
1 h 48 min with one process. The longest run (``MCScheduler default``,
1738 s) sets the lower limit.

Drift checks
------------

The library follows the code of one Zephyr commit, the pin
(Zephyr v4.5.0, ``41d10b59730``, also in the prose of :external+formal:tla:mod:`arch/arm/CortexM.tla <CortexM>`;
it was ``770fdef1567`` until 2026-11-01). Two scripts
compare the pin with another commit. They read the Zephyr tree only with
``git grep``, ``git show`` and ``git archive`` of a commit. Nothing runs
them automatically yet.

Body hashes
~~~~~~~~~~~

:file:`scripts/tla/c_function_hashes.py` finds the definition of each name of an
``@c-function`` tag. It removes the comments and the whitespace, and it
hashes the C tokens of the signature and the body. The record
:file:`c-functions.json` holds, for each name, each definition with its file,
line and hash, and the full hash of the pin.

The script finds functions, static inline functions of headers, aliases
(``FUNC_ALIAS``, ``ALIAS_OF``), macros (``#define``) and assembly routines
(``SECTION_FUNC`` in a ``.S`` file). A name can have more than one
definition: one for each timeout backend (``z_timeout_q_insert``), one for
each ``#if`` branch (:dox_api:`irq_lock`), or an inline function and an alias
(``z_arm_int_exit``). The record holds all of them. The search scope is
the code of the safety case on Cortex-M: :file:`kernel/`, :file:`include/zephyr/`
without other architectures, :file:`arch/arm/` without Cortex-A/R, and the
SysTick driver files. If a name has no definition, the script looks for
``z_impl_<name>`` (a system call).

The modes:

.. code-block:: console

   scripts/tla/c_function_hashes.py tags                  # each tag at the pin
   scripts/tla/c_function_hashes.py check --against <rev> # record vs. commit
   scripts/tla/c_function_hashes.py check --against <rev> --diff
   scripts/tla/c_function_hashes.py log --range <pin>..<rev>
   scripts/tla/c_function_hashes.py record --commit <rev> # new pin

- ``tags`` finds a tag without a definition at the pin (the stale tag
  ``z_abort_timeout`` of 2026-10-29 is this case). It also finds a tag that
  is not in the record, a record entry without a tag, and a pin in
  :external+formal:tla:mod:`arch/arm/CortexM.tla <CortexM>` that is not the pin of the record. It lists each
  wrapper (a body of one statement) whose callee has no tag.
- ``check`` gives one result for each definition: ``unchanged``,
  ``shifted`` (other line), ``moved`` (other file, same hash), ``changed``,
  ``changed-trace`` (only ``SYS_PORT_TRACING_*`` or ``LOG_*`` statements
  changed), ``moved-changed``, ``missing`` or ``added`` (a new definition,
  for example a new backend). ``--diff`` shows the source diff without
  comments.
- ``log`` compares each commit with its first parent and names the
  commit that changed a recorded body. ``--range A..B`` takes the commits
  that change a file of the record.

The exit status is 0 without a difference, 1 with a difference, and 2 on
a setup error.

Uses graph
~~~~~~~~~~

``scripts/tla/uses_graph_diff.py --other <rev>`` runs the generator scripts of
the unit map (copies in :file:`scripts/tla/unitmap/`) on the pin and on ``<rev>``.
It extracts the necessary directories with ``git archive`` into
:file:`build/drift/unitmap/`. It reports:

- the new and the removed edges between the components after the cuts
  (``meta.layers.edges`` of :file:`units.yaml`);
- the new and the removed cut edges (hooks);
- each edge from a component to a component of a higher layer (world,
  foundation, scheduler, kernel API, client);
- the new, the removed and the unknown unit files. A file that is not in
  the table of :file:`gen.py` gets the group ``New``.

``--reference <units.yaml>`` compares the output for the pin with the unit
map of the original scripts. At the pin, the copies give the same edges,
cuts and components. The script needs universal-ctags 6.x and PyYAML.

What the checks do not detect
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A changed hash means that the text changed, not that the behavior
changed. A refactor gives a changed hash: ``772e73c8aac`` changes eight
recorded bodies: it replaces the calls of the scheduler lock with
helpers, and the behavior stays the same. Thus each change needs a
review.

The checks do not detect:

- A change of a callee without a tag. The hash covers the text of the
  tagged function only. ``sys_clock_announce()`` is a wrapper of
  ``sys_clock_announce_locked()``, so its hash does not see a change of
  the announce algorithm. The mode ``tags`` lists such wrappers.
- A change of a macro that a body uses (:dox_api:`K_SPINLOCK`,
  ``Z_SCHED_SPINLOCK``), and of an inline function of a library header.
  Only a tagged macro has a hash.
- A call through a function pointer: timeout handlers, walk callbacks,
  work handlers. The callee is not in the text, and the uses graph has no
  edge for it.
- The Kconfig selection. The scripts read all ``#if`` branches. A change in
  a branch that a product does not build is a change. A new default in a
  Kconfig file is not a change. The record does not say which definition
  (which backend) a product builds.
- A change of data: a new field of ``struct k_thread``, or a new initial
  value in a static initializer.
- The file and line locations of the ``@assumption`` tags.
- The uses graph is lexical: it has no preprocessor, and it does not see
  calls through function pointers or inside most macros (see the limits in
  :file:`units.yaml`).

A drift job
~~~~~~~~~~~

The tags and hashes are the pointer from the specs to the code. The
detectors of a behavior change are the tests of the real code: the unit
tests, the contract tests and the trace checks. A drift job uses the
scripts to find the specs that a new commit touches. A periodic job does
these steps for a new upstream commit ``<rev>``:

1. Run ``c_function_hashes.py tags``. If a tag is stale, stop: correct
   the tag first.
2. Run ``c_function_hashes.py check --against <rev> --diff``. For each
   result that is not ``unchanged`` or ``shifted``, run ``log --range
   <pin>..<rev>`` to find the commit.
3. Run ``uses_graph_diff.py --other <rev>``. A new edge, a new cut or an
   edge against the layer order is a design change. Compare it with the
   ``INSTANCE`` and ``EXTENDS`` relations of the modules.
4. Build the unit apps against ``<rev>``. Run the unit tests, the contract
   tests and the trace checks.
5. Review each change against the operator that has the tag. Change the
   spec, or record a finding.
6. Move the pin: run ``record --commit <rev>``, change the pin in
   :external+formal:tla:mod:`arch/arm/CortexM.tla <CortexM>`, and commit both together.

Run ``record`` again after each change of a tag. Else ``tags`` reports the
difference.
