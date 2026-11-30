..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

Purpose
=======

The model is one of four artifacts that must be consistent for each kernel
object: the requirements (``ZEP-SRS-*``), the design (this model), the
implementation (``zephyr/kernel/*.c``) and the tests. The model has these
jobs:

- **A review item.** Each requirement is a property of the model, and each
  property traces to a requirement. A review compares the two. A gap is a
  finding, and the finding changes one artifact.
- **An oracle for the unit tests.** The unit tests in
  ``tests/kernel/unit/`` write a trace of each run. TLC checks that each
  trace is a behavior of the model (trace validation).
- **A source of tests.** TLC behaviors give call sequences for tests on
  the unit test board and on the real kernel.
- **The contract of the scheduler fakes.** The unit tests replace the
  scheduler with fakes. The scheduler contract of this model (the module
  :tla:mod:`Scheduler` below) is the contract that a reference fake implements and that contract tests
  check against the real ``kernel/sched.c``.

The model does not prove the C code. It proves properties of the model.
The connection to the code comes from trace validation, from the tests that
the model gives, and from reviews.
