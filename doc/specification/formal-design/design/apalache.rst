..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

The style for Apalache
======================

Apalache is a symbolic model checker for TLA+. It checks inductive
invariants and handles large integers, which TLC cannot list. It comes in
roadmap step 5. The specs keep a style that it can read from the start:

- Type annotations on each variable and constant (``\* @type: ...;``).
  Apalache reads the annotation only between the keyword and the name.
  A single ``CONSTANT`` statement with a doc comment (the Kconfig tags) has
  the form ``CONSTANT`` / ``\* @type: Bool;`` / ``UseSwitch``, on three
  lines. An annotation in the doc comment before the keyword is not read.
- An operator gives values of one type. For "no thread",
  :tla:def:`WaitQueue!Head` and :tla:def:`WaitQueue!WalkStop` give the constant
  ``NoThread`` (a thread value that is not in ``Threads``), not the object
  ``None``. :tla:mod:`Scheduler` sets ``NoThread`` to ``Idle`` (decision D15 of
  2026-10-31).
- A type annotation on each operator that reads a record field of its
  parameter, and on each generic helper (``Seq(a) => Set(a)``). Apalache
  cannot infer the record type from ``r.count`` alone. A type alias
  (``\* @typeAlias: semRes = { count: Int, limit: Int };``) keeps the
  annotations short.
- No ``CONSTANT`` operators (see :ref:`tla-composition-pattern`).
- No ``LAMBDA`` as an operator argument. A ``LAMBDA`` cannot have an
  annotation, so a ``LAMBDA`` that reads a record field does not
  type-check. Use a named operator.
- A range has constant bounds: ``1..Cardinality(W(o))`` and
  ``0..n`` with a parameter ``n`` are not accepted. A bound can be a
  constant definition (``0..MaxHeight`` in :tla:def:`Timeout!Log2Ceil`) or
  computed from constants (``1..(Cardinality(Entries) + 1)`` in
  :tla:def:`Timeout!InsertAny`, where :tla:def:`Insert <Timeout!Insert>` selects the valid positions).
  A sequence with a length that depends on the state is a function on a
  constant domain, cut with ``FunAsSeq(f, len, capacity)`` of the
  standard module ``Apalache`` (decision D16 of 2026-10-31):
  :tla:def:`WaitQueue!Ordered` and the wake calls of :tla:def:`Waitable!Flush` use
  ``1..Cardinality(Threads)`` and a filler after the last element. TLC
  evaluates ``f`` on all of ``1..capacity``, so ``f`` must be defined
  there. ``lib/Apalache.tla`` is an unchanged copy of the module of
  Apalache 0.62.4 for TLC (``tla2tools.jar`` has no such module). Apalache
  uses its own copy (``scripts/tla/run_apalache.sh`` removes the file).
- ``CHOOSE`` only over finite sets.
- Each ``CHOOSE`` has exactly one witness, and an invariant or an example
  test checks this: :tla:def:`RanksDistinct <WaitQueue!RanksDistinct>` and :tla:def:`BestIsHead <WaitQueue!BestIsHead>` for
  :tla:def:`WaitQueue!Best` and :tla:def:`Ordered <WaitQueue!Ordered>`, the test "Log2Ceil one witness" in
  ``verification/mc/kernel/timeout/MCTimeoutTest`` for :tla:def:`Timeout!Log2Ceil`.
  Each ``CASE`` has guards that do not overlap, or an ``OTHER``. The reason:
  TLC, TLAPM and Apalache give these constructs different meanings when more
  than one witness exists or when guards overlap (TLA+ RFC 26, open). With
  this rule, a difference between TLC and Apalache has a real cause.
- Records with a fixed set of fields.
- No ``RECURSIVE`` operators (Apalache needs unroll limits for them).

The doc extension takes ``@type`` and ``@typeAlias`` lines as tags, so
they do not show in the rendered prose.
