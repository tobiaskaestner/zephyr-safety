..
   Copyright (c) 2026 inovex GmbH
   SPDX-License-Identifier: Apache-2.0

Open points
===========

1. Done (2026-10-21): Apalache accepts operators as arguments for the
   template (see :ref:`tla-composition-pattern`).
2. Abort: :tla:def:`Scheduler!Abort` models ``k_thread_abort()`` of a waiter
   (2026-10-27). Open: state the documented limits (``kernel.h``) as
   expected violations in the object models. The mutex has
   no reaction to the abort of a waiter (the owner stays boosted), and
   ``k_poll()`` leaves registrations (finding F3 of the paper check).
3. The common properties C1 to C14 of the paper check: decide which ones
   become common requirements (roadmap step 2.1).
4. No requirement states the order rule of the wait queues for all
   objects. ``ZEP-SRS-5-14`` states "the highest-priority waiting thread"
   for the semaphore only. The order of arrival among waiters with the
   same priority is a requirement only for mailboxes (``mailboxes.sdoc``)
   and for ready threads (``ZEP-SRS-2-13``). Candidate for a common
   requirement (property C4 of the paper check).
5. The possible defects F1 to F5 of the paper check: confirm them with
   tests before an upstream report.
