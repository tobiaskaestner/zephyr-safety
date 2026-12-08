..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

Behavior part and property part
===============================

Decided on 2026-10-28 (roadmap, "Method decision 2026-10-28"). Each spec
has two parts (named "descriptive layer" and "normative layer" until
2026-10-30):

- **Behavior part: the operators.** They follow the C code
  (``@c-function``), also where the code is surprising. An operator is
  never adjusted to the intent. The unit tests check the code against the
  operators, later trace validation too. An incidental choice of the code,
  which no document promises, is a free choice in the model.
- **Property part: the properties.** Each property is written from its
  own source, before a look at the code if possible: a requirement
  (``@source ZEP-SRS-2-13``) or a document (``@source doc:<page>``). Where
  the source text has more than one reading, the comment of the property
  or the register of findings states the reading. A property can read a
  history variable that records what the source names (``readySince`` for
  "ready the longest"). Such a variable is not a field of the code.

A property of the property part that fails on the model is a design finding.
Its run expects the failure (the ``mc.yaml`` of the model, with a comment
that names the finding). A property that cannot be written,
because the sources say nothing, is a finding too. One register holds all
findings (the workspace notes ``claude/kernel-unit/tla/findings.md`` for now).
Each finding gets a class: defect, intended but undocumented, accepted
deviation, or open.

The pilot is ``kernel/Scheduler`` (finding P7, 2026-10-28). The properties of
its property part are :tla:def:`PreemptibleRunsHighest <Scheduler!PreemptibleRunsHighest>` (ZEP-SRS-2-9, 2-12),
:tla:def:`SwitchSelectsHighest <Scheduler!SwitchSelectsHighest>` (2-12), :tla:def:`TieGoesToLongestReady <Scheduler!TieGoesToLongestReady>` (2-13) and
:tla:def:`CoopKeepsCpu <Scheduler!CoopKeepsCpu>` (2-14). The configurations ``p7_*`` and ``coop_rule`` of
``verification/mc/kernel/scheduler/MCScheduler`` check them. The last two
properties fail as expected. Round A of :tla:mod:`CortexM` (2026-10-29) added
:tla:def:`UnlockPreempts <Scheduler!UnlockPreempts>` (2-9, finding P2-w, configurations ``p2_window*``),
:tla:def:`BlockedLosesCpu <Scheduler!BlockedLosesCpu>` (2-12, 2-14, candidate finding SW-1, configuration
``gap_coop_pendsv``) and the assumption of use :tla:def:`NoSwitchWhileLocked <Scheduler!NoSwitchWhileLocked>`. The
configurations with the suffix ``_pendsv`` check the variant ``arch_swap()``.
