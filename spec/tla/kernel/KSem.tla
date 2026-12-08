-------------------------------- MODULE KSem --------------------------------
(***************************************************************************)
(* The contract module of the semaphore, kernel/sem.c (Zephyr v4.5.0,     *)
(* 41d10b59730), on the library: an instance of the template Waitable on   *)
(* the scheduler contract. It replaces the proof of concept of the         *)
(* workspace notes (tla/KSem.tla), which had its own wait queue, its own   *)
(* timeout and free interleaving.                                          *)
(*                                                                         *)
(* Grain: coarse. Each call of k_sem_give(), k_sem_take() and              *)
(* k_sem_reset() is one step: sem.c locks sem_lock before it reads the     *)
(* count or uses the wait queue, and releases it once as its last call     *)
(* (k_spin_unlock(), z_reschedule() or z_pend_curr()). On one CPU the lock *)
(* also locks the interrupts. This is the grain assumption of the module:  *)
(* the lock spy of the unit tests and the CBMC harness check it (see the   *)
(* consistency record of k_sem). k_sem_init() takes no lock: the step is   *)
(* atomic only if no other actor uses the semaphore (ReInit).              *)
(*                                                                         *)
(* All semaphores share one lock: the model has one semaphore lock for    *)
(* all objects. This is the code on UP, and with SMP only when             *)
(* CONFIG_SEM_LOCK_STRIPES = 1 (the default). With SMP and more stripes,   *)
(* sem_spinlock_get() returns one of several locks, and the model does not *)
(* cover that code. At the coarse grain the sharing is not visible: the    *)
(* steps on two semaphores are atomic each.                                *)
(*                                                                         *)
(* The resource of a semaphore o is r[o] = [init, count, limit]: init is   *)
(* TRUE after a k_sem_init() that returned 0, count and limit are the      *)
(* fields of struct k_sem. tokens is a ghost variable of the property      *)
(* part (TokenConservation).                                               *)
(*                                                                         *)
(* Next has the most general environment: the API calls of each actor on   *)
(* each semaphore, and Scheduler!EnvNext (timeouts, preemption, aborts,    *)
(* priority changes, the outer interrupt lock). The bounds are constants:  *)
(* the threads, the ISRs, the semaphores, the arguments of k_sem_init()    *)
(* (InitArgs), the priorities (InitPrios, EnvPrios) and the nesting of the *)
(* outer lock (MaxIrqNest).                                                *)
(*                                                                         *)
(* Not in the module: k_sem_count_get() (a read without the lock, a query  *)
(* of the count), the z_vrfy_k_sem_*() functions of CONFIG_USERSPACE (a    *)
(* check of the object, then the same call), CONFIG_OBJ_CORE_SEM (a link   *)
(* into a list that no property reads), the tracing hooks.                 *)
(***************************************************************************)
EXTENDS Integers, Sequences, FiniteSets

-----------------------------------------------------------------------------
(* Constants and variables *)

CONSTANTS
    \* The parameters of Scheduler (see there). Objs are the semaphores.
    \* @type: Set(THREAD);
    Threads,
    \* @type: Set(OBJ);
    Objs,
    \* @type: OBJ;
    None,
    \* @type: Set(THREAD);
    Isrs,
    \* @type: THREAD -> CPU;
    IsrCpu,
    \* @type: Int;
    MaxIrqNest,
    \* @type: THREAD;
    Idle,
    \* @type: Set(DATA);
    Data,
    \* @type: DATA;
    NoData,
    \* @type: THREAD -> OBJ;
    JoinQ,
    \* @type: Set(CPU);
    CPUS,
    \* @type: Bool;
    UseSwitch,
    \* @type: Str;
    Backend,
    \* @type: Int;
    HeapCapacity,
    \* The pairs <<initial_count, limit>> that k_sem_init() can get.
    \* @type: Set(Seq(Int));
    InitArgs,
    \* The largest value of the unsigned count (UINT_MAX, scaled down).
    \* @type: Int;
    UMax,
    \* The model priorities of the threads in the initial state.
    \* @type: Set(Int);
    InitPrios,
    \* The model priorities that k_thread_priority_set() can give ({}: no
    \* priority change).
    \* @type: Set(Int);
    EnvPrios

\* The argument check of k_sem_init() with CHECKIF() (Kconfig kind 5, the
\* fault model): TRUE with CONFIG_RUNTIME_ERROR_CHECKS (-EINVAL), FALSE
\* with CONFIG_NO_RUNTIME_CHECKS (no check). CONFIG_ASSERT_ON_ERRORS (an
\* assertion) is not in the model.
\* @kconfig CONFIG_RUNTIME_ERROR_CHECKS CONFIG_NO_RUNTIME_CHECKS
CONSTANT
    \* @type: Bool;
    RuntimeChecks

\* The poll events of the semaphore (Kconfig kind 2): with CONFIG_POLL,
\* give calls z_handle_obj_poll_events(). Reset does not (since v4.5.0,
\* commit a08e6b95976).
\* @kconfig CONFIG_POLL
CONSTANT
    \* @type: Bool;
    Poll

\* A condition of use: FALSE if the client calls k_sem_init() only on a
\* semaphore that no other actor uses. TRUE lets a thread initialize a
\* semaphore again at any time (z_vrfy_k_sem_init() accepts an initialized
\* object, finding 9 of the sem findings): with waiters, the code has
\* undefined behavior (Scheduler!WaitqInit, finding P6-u).
CONSTANT
    \* @type: Bool;
    ReInit

\* A condition of use: FALSE if an ISR calls k_sem_take() only with
\* K_NO_WAIT (ZEP-SRS-5-20, the __ASSERT() of sem.c). TRUE lets an ISR
\* wait: the scheduler panics (Scheduler!PendCurr, detector NoPanic).
CONSTANT
    \* @type: Bool;
    IsrWaits

\* Each element of InitArgs is a pair in (0..UMax) \X (0..UMax). The form
\* with Len is the same set for TLC, and Apalache can type it: the
\* observation has the arguments in the field args, which is <<>> before
\* the first call (Waitable!NoObs), so args is a sequence and not a tuple.
ASSUME \A x \in InitArgs : Len(x) = 2 /\ x[1] \in 0..UMax /\ x[2] \in 0..UMax
ASSUME {RuntimeChecks, Poll, ReInit, IsrWaits} \subseteq BOOLEAN
ASSUME \A t \in Threads : JoinQ[t] = None

VARIABLES
    \* The variables of Scheduler (see there).
    \* @type: THREAD -> Str;
    tstate,
    \* @type: THREAD -> Int;
    prio,
    \* @type: CPU -> THREAD;
    cur,
    \* @type: THREAD -> Int;
    swapRet,
    \* @type: THREAD -> DATA;
    swapData,
    \* @type: Str;
    panic,
    \* @type: THREAD -> Int;
    rqStamp,
    \* @type: Bool;
    preemptOk,
    \* @type: THREAD -> Int;
    readySince,
    \* @type: THREAD -> OBJ;
    pendedOn,
    \* @type: THREAD -> Int;
    stamp,
    \* @type: Seq(THREAD);
    tq,
    \* @type: { op: Str, n: Int, cost: Int };
    tqCost,
    \* @type: CPU -> Int;
    irqNest,
    \* @type: CPU -> Bool;
    pendsv,
    \* The fields of each semaphore: [init, count, limit].
    \* @type: OBJ -> $sem;
    r,
    \* The semaphore of the wait of each thread (Waitable).
    \* @type: THREAD -> OBJ;
    req,
    \* Ghost: the tokens that the API made available and that no take has
    \* consumed, for each semaphore (TokenConservation).
    \* @type: OBJ -> Int;
    tokens,
    \* The observation of the last step (Waitable).
    \* @type: $obs;
    obs

\* The template, on the same variables.
W == INSTANCE Waitable

\* The scheduler contract.
S == INSTANCE Scheduler

\* The types of the fields of a semaphore and of the observation of a step
\* (Waitable, with the type call of Waitable). The field args of the
\* observation has the arguments of k_sem_init().
\* @typeAlias: sem = { init: Bool, count: Int, limit: Int };
\* @typeAlias: obs = { actor: THREAD, op: Str, obj: OBJ, args: Seq(Int), timeout: Str, calls: Seq($call), ret: Int, woken: Set(THREAD) };
KSem_typedefs == TRUE

\* The variables of the scheduler, named here: TLC does not evaluate UNCHANGED
\* of a tuple that a definition of an instance gives (design note, "TLC and
\* nested instances").
schedVars == <<tstate, prio, cur, swapRet, swapData, panic, rqStamp, preemptOk, readySince,
               pendedOn, stamp, tq, tqCost, irqNest, pendsv>>

vars == <<schedVars, r, req, tokens, obs>>

\* All variables but the observation: the state of the model. The
\* observation is a function of the last step only.
stateVars == <<schedVars, r, req, tokens>>

Actors == Threads \cup Isrs

\* Return values, with the values of the C error codes.
OK     == S!OK
EAGAIN == S!EAGAIN
EBUSY  == -16
EINVAL == -22
NoRet  == S!NoRet

\* K_POLL_STATE_SEM_AVAILABLE (kernel.h: bit 1 of the poll states).
PollSemAvailable == 2

\* The timeouts of a take. "TICKS" is any finite timeout.
Timeouts == {"NO_WAIT", "FOREVER", "TICKS"}

-----------------------------------------------------------------------------
(* Template operators. The operators of the semaphore for the template.    *)

\* The fields of a semaphore memory that k_sem_init() did not initialize.
NoSem == [init |-> FALSE, count |-> 0, limit |-> 0]

\* The count: the measure of the resource in the call records.
\* @type: ($sem) => Int;
SemCount(x) == x.count

\* A take succeeds now: count > 0 (sem.c:161).
\* @type: ($sem) => Bool;
SemAvail(x) == x.count > 0

\* The take decrements the count (sem.c:162).
\* @type: ($sem) => $sem;
SemConsume(x) == [x EXCEPT !.count = @ - 1]

\* Unsigned increment of the count, with wrap (count += 1U).
Inc(c) == IF c = UMax THEN 0 ELSE c + 1

\* A give without a waiter: the count increments if it is not the limit
\* (sem.c:127, the comparison is !=, not <).
\* @type: ($sem) => $sem;
SemSettle(x) == [x EXCEPT !.count = IF x.count # x.limit THEN Inc(x.count) ELSE x.count]

\* The reset sets the count to 0 (sem.c:193).
\* @type: ($sem) => $sem;
SemFlushR(x) == [x EXCEPT !.count = 0]

\* The argument check of k_sem_init() (sem.c:72): only with runtime
\* checks.
\* @type: (Seq(Int)) => Bool;
SemValid(args) == ~(RuntimeChecks /\ (args[2] = 0 \/ args[1] > args[2]))

\* The fields after k_sem_init(args).
\* @type: (Seq(Int)) => $sem;
SemNew(args) == [init |-> TRUE, count |-> args[1], limit |-> args[2]]

\* The woken threads of a give that hold a token: they will return 0.
Inflight(o) == Cardinality({t \in Threads : req[t] = o /\ swapRet[t] = OK})

-----------------------------------------------------------------------------
(* Initial state. The threads are ready with priorities from InitPrios, no *)
(* thread waits, the memory of each semaphore is not initialized.          *)

Init ==
    /\ \E p0 \in [Threads -> InitPrios] : S!InitState(p0)
    /\ r = [o \in Objs |-> NoSem]
    /\ req = [t \in Threads |-> None]
    /\ tokens = [o \in Objs |-> 0]
    /\ obs = W!NoObs

-----------------------------------------------------------------------------
(* Step actions *)

\* z_impl_k_sem_init() by thread a. A condition of use: the semaphore is
\* not in use (ReInit).
\* @kind action
\* @c-function z_impl_k_sem_init
\* @c-api-function k_sem_init
SemInit(o, a, args) ==
    /\ ~r[o].init \/ ReInit
    /\ W!InitOp(o, a, args, SemValid, SemNew, EINVAL, SemCount)
    \* API view: after the init, args[1] tokens are available. The tokens of
    \* woken threads stay with these threads.
    /\ tokens' = IF SemValid(args) THEN [tokens EXCEPT ![o] = @ - r[o].count + args[1]]
                 ELSE tokens

\* z_impl_k_sem_give() by actor a: a hand-over to the best waiter, or an
\* increment up to the limit and the poll signal.
\* @kind action
\* @c-function z_impl_k_sem_give
\* @c-api-function k_sem_give
Give(o, a) ==
    /\ r[o].init
    /\ W!Give(o, a, SemSettle, SemCount, Poll, PollSemAvailable)
    \* API view: a give at the limit without a waiter has no effect.
    /\ tokens' = IF S!HasWaiters(o) \/ r[o].count < r[o].limit
                   THEN [tokens EXCEPT ![o] = @ + 1] ELSE tokens

\* z_impl_k_sem_take() by actor a with the timeout to. A condition of use:
\* an ISR does not wait (IsrWaits).
\* @kind action
\* @c-function z_impl_k_sem_take
\* @c-api-function k_sem_take
Take(o, a, to) ==
    /\ r[o].init
    /\ (a \in Isrs /\ to # "NO_WAIT") => IsrWaits
    /\ W!Take(o, a, to, SemAvail, SemConsume, EBUSY, SemCount)
    /\ tokens' = IF SemAvail(r[o]) THEN [tokens EXCEPT ![o] = @ - 1] ELSE tokens

\* z_impl_k_sem_reset() by actor a: the flush of the template with
\* -EAGAIN and the count 0. The poll events get no signal, also with
\* CONFIG_POLL (a08e6b95976): after a reset no token is available. The
\* argument Notify of the flush is FALSE.
\* @kind action
\* @c-function z_impl_k_sem_reset
\* @c-api-function k_sem_reset
Reset(o, a) ==
    /\ r[o].init
    /\ W!Flush(o, a, EAGAIN, SemFlushR, SemCount, FALSE, PollSemAvailable)
    \* API view: the reset discards the available tokens.
    /\ tokens' = [tokens EXCEPT ![o] = @ - r[o].count]

\* The return of k_sem_take() after a wait: the value of z_pend_curr()
\* (sem.c:176), without a change.
\* @kind action
\* @c-function z_impl_k_sem_take
\* @c-api-function k_sem_take
TakeReturn(t) ==
    /\ W!ResumeOp(t)
    /\ tokens' = IF swapRet[t] = OK THEN [tokens EXCEPT ![req[t]] = @ - 1] ELSE tokens

\* A step of the environment of the scheduler. A thread that dies before it
\* returns from a hand-over takes its token with it.
\* @kind action
Env ==
    /\ W!EnvStep(EnvPrios)
    /\ tokens' = [o \in Objs |->
                    tokens[o] - Cardinality({t \in Threads : req[t] = o /\ swapRet[t] = OK
                                                             /\ tstate'[t] = "dead"})]

-----------------------------------------------------------------------------
(* Next-state relation *)

\* The steps of the API calls, for the mutant module (one disjunct each).
InitNext   == \E o \in Objs, a \in Threads, args \in InitArgs : SemInit(o, a, args)
GiveNext   == \E o \in Objs, a \in Actors : Give(o, a)
TakeNext   == \E o \in Objs, a \in Actors, to \in Timeouts : Take(o, a, to)
ResetNext  == \E o \in Objs, a \in Actors : Reset(o, a)
ReturnNext == \E t \in Threads : TakeReturn(t)

\* After a panic or undefined behavior the system does nothing. This step
\* is not a deadlock.
Halted == panic # "none" /\ UNCHANGED vars

Next ==
    \/ InitNext
    \/ GiveNext
    \/ TakeNext
    \/ ResetNext
    \/ ReturnNext
    \/ Env
    \/ Halted

\* Fairness: the environment of the scheduler (an armed timeout expires, the
\* CPU selects again, a pending PendSV runs) and the return of a woken
\* thread that runs. The API calls have no fairness.
Fairness ==
    /\ S!Fairness
    /\ \A t \in Threads : WF_vars(TakeReturn(t))

Spec == Init /\ [][Next]_vars /\ Fairness

-----------------------------------------------------------------------------
(* Behavior properties *)

\* @kind invariant
TypeOK ==
    /\ S!TypeOK
    /\ r \in [Objs -> [init : BOOLEAN, count : 0..UMax, limit : 0..UMax]]
    /\ req \in [Threads -> Objs \cup {None}]
    /\ obs.op \in {"none", "init", "give", "take", "flush", "resume", "env"}

\* @kind invariant
ReqIsWait == W!ReqIsWait

\* Each step of an API call that takes sem_lock has the lock as its first
\* call and one release as its last call (the grain assumption, in the
\* terms of the call record). An action property: it reads obs'.
\* @kind action-property
CallsHoldLock ==
    [][obs'.op \in {"give", "take", "flush"} => W!LockDiscipline(obs'.calls)]_vars

-----------------------------------------------------------------------------
(* Requirement properties. Each one states one reading of a requirement of *)
(* doc/reqmgmt/docs/software_requirements/semaphore.sdoc. The readings     *)
(* are in the comment of each property. Where an action property reads    *)
(* the step, it reads obs' and the state, never obs: the models can then   *)
(* use a view without obs.                                                 *)

\* Reading: the count of an initialized semaphore is never above its
\* limit. This follows from the init check (5-18: it rejects an initial
\* count above the limit) and the give at the limit (5-19: the count stays).
\* The init that sets the limit is InitSetsFields (5-4).
\* Only with runtime checks: without them, the init accepts any count, and
\* a give above the limit increments the count (comparison !=, finding 1
\* of the sem findings).
\* @kind invariant
\* @kconfig CONFIG_RUNTIME_ERROR_CHECKS
\* @source ZEP-SRS-5-18
\* @source ZEP-SRS-5-19
CountLeLimit == RuntimeChecks => \A o \in Objs : r[o].init => r[o].count <= r[o].limit

\* Reading: a thread waits on a semaphore only while its count is 0 (5-8:
\* "while the count is zero ... block the thread"; with the count above 0,
\* the thread acquires it at once, 5-7). The wait ends by a hand-over of a
\* give, by the timeout or by a reset; each one is a step of the model.
\* @kind invariant
\* @source ZEP-SRS-5-8
NoWaitWhileAvailable == \A o \in Objs : r[o].count > 0 => S!WQ!W(o) = {}

\* Reading: no token is lost or made twice. The ghost tokens counts with
\* the API rules: +1 for a give that wakes a waiter or increments the count
\* (5-13, 5-14), -1 for a take that returns 0 (5-7), and a reset discards
\* the count (5-16). Each token is in the count or held by exactly one
\* woken thread that has not returned yet.
\* @kind invariant
\* @source ZEP-SRS-5-7
\* @source ZEP-SRS-5-13
\* @source ZEP-SRS-5-14
TokenConservation == \A o \in Objs : tokens[o] = r[o].count + Inflight(o)

\* Reading: a give wakes a waiting thread if one waits, and then the count
\* does not change (the woken thread acquires the semaphore, 5-14). Else
\* the give increments the count, but not above the limit: 5-13 asks for
\* the increment only without a waiter and below the maximum, and 5-19
\* asks for no change at the maximum. With runtime checks the property
\* holds for each init. Without them it holds only under the condition of
\* use AoU-SEM-NRC (valid init arguments, configuration nochecks_valid):
\* the code compares with != (sem.c:105), so a give above the limit
\* increments the count (sem finding 1).
\* @kind action-property
\* @kconfig CONFIG_RUNTIME_ERROR_CHECKS
\* @source ZEP-SRS-5-13
\* @source ZEP-SRS-5-14
\* @source ZEP-SRS-5-19
GiveHandsOverOrCounts ==
    [][obs'.op = "give" =>
         LET o == obs'.obj IN
         IF S!HasWaiters(o)
           THEN /\ Cardinality(obs'.woken) = 1
                /\ r'[o].count = r[o].count
           ELSE /\ obs'.woken = {}
                /\ r'[o].count = IF r[o].count < r[o].limit THEN r[o].count + 1
                                 ELSE r[o].count]_vars

\* Reading: the thread that a give wakes has the highest priority of the
\* waiting threads, and of these it has waited longest (5-14). The stamp is
\* the order of arrival: the woken thread has the smallest stamp of the
\* waiters with its priority. The state before the step has the wait queue.
\* @kind action-property
\* @source ZEP-SRS-5-14
GiveWakesHighest ==
    [][(obs'.op = "give" /\ obs'.woken # {}) =>
         \A t \in obs'.woken, u \in S!WQ!W(obs'.obj) :
             /\ prio[u] <= prio[t]
             /\ (prio[u] = prio[t] => stamp[t] <= stamp[u])]_vars

\* Reading: a take with the count above 0 returns 0 and decrements the
\* count (5-7). A take of a thread or an ISR with the count 0 and K_NO_WAIT
\* returns -EBUSY without a wait (5-11): the count and the wait queues do
\* not change. A take of a thread with the count 0 and a timeout other than
\* K_NO_WAIT waits (5-8). The end of the wait is the hand-over of a give,
\* the timeout or a reset (WaitResult, TimeoutReturnsEagain, ResetWakesAll,
\* WaiterServedIfGives).
\* @kind action-property
\* @source ZEP-SRS-5-7
\* @source ZEP-SRS-5-8
\* @source ZEP-SRS-5-11
TakeResult ==
    [][obs'.op = "take" =>
         LET o == obs'.obj
             a == obs'.actor
         IN  /\ r[o].count > 0 => (obs'.ret = OK /\ r'[o].count = r[o].count - 1)
             /\ (r[o].count = 0 /\ obs'.timeout = "NO_WAIT") =>
                    (obs'.ret = EBUSY /\ r'[o].count = 0 /\ pendedOn' = pendedOn)
             /\ (r[o].count = 0 /\ obs'.timeout # "NO_WAIT" /\ a \in Threads) =>
                    pendedOn'[a] = o]_vars

\* Reading: after an init that returns 0, the count of the semaphore is the
\* initial count, args[1] (5-5), the limit is the limit argument, args[2]
\* (5-4), and no thread waits on it (5-5). An init of a semaphore with
\* waiters has undefined behavior (finding P6-u, the model stops with
\* panic = "undefined"), so the reading covers the init without waiters.
\* @kind action-property
\* @source ZEP-SRS-5-4
\* @source ZEP-SRS-5-5
InitSetsFields ==
    [][(obs'.op = "init" /\ obs'.ret = OK /\ ~S!HasWaiters(obs'.obj)) =>
         LET o == obs'.obj IN
         /\ r'[o].count = obs'.args[1]
         /\ r'[o].limit = obs'.args[2]
         /\ ~\E t \in Threads : pendedOn'[t] = o]_vars

\* Reading: with runtime checks, an init with the limit 0 or with an initial
\* count above the limit returns -EINVAL (5-18). It changes neither the
\* fields of the semaphore nor its wait queue.
\* @kind action-property
\* @source ZEP-SRS-5-18
InitRejectsInvalid ==
    [][(obs'.op = "init" /\ RuntimeChecks
        /\ (obs'.args[2] = 0 \/ obs'.args[1] > obs'.args[2])) =>
         LET o == obs'.obj IN
         /\ obs'.ret = EINVAL
         /\ r'[o] = r[o]
         /\ pendedOn' = pendedOn]_vars

\* Reading: a reset sets the count to 0 (5-16), and each thread that waited
\* returns the error of a wait timeout, -EAGAIN (5-17, 5-10). No thread
\* waits after the reset.
\* @kind action-property
\* @source ZEP-SRS-5-16
\* @source ZEP-SRS-5-17
ResetWakesAll ==
    [][obs'.op = "flush" =>
         LET o == obs'.obj IN
         /\ r'[o].count = 0
         /\ S!WQ!W(o) = obs'.woken
         /\ \A t \in obs'.woken : tstate'[t] = "ready" /\ swapRet'[t] = EAGAIN
         /\ ~\E t \in Threads : pendedOn'[t] = o]_vars

\* Reading: a thread that leaves the wait queue of a semaphore through the
\* timeout step of the scheduler (ThreadTimeout: the first entry of the
\* timeout queue expires) gets -EAGAIN as its return value (5-10). The
\* take returns it when the thread resumes: ResumeOp returns swapRet
\* without a change (WaitResult). The check reads the step: an "env" step
\* that removes the head of the timeout queue, where this thread waited and
\* does not die (an abort also removes it, but the thread is dead).
\* @kind action-property
\* @source ZEP-SRS-5-10
TimeoutReturnsEagain ==
    [][(obs'.op = "env" /\ tq # <<>> /\ tq' = Tail(tq)
        /\ pendedOn[Head(tq)] \in Objs /\ tstate'[Head(tq)] # "dead") =>
         swapRet'[Head(tq)] = EAGAIN]_vars

\* Reading: a take that waited returns 0 (a give handed the semaphore
\* over) or -EAGAIN (the timeout expired or a reset aborted the wait). No
\* other value. The check that the timeout gives -EAGAIN is
\* TimeoutReturnsEagain (5-10), and ResetWakesAll checks the reset (5-17).
\* @kind action-property
\* @source ZEP-SRS-5-10
WaitResult == [][obs'.op = "resume" => obs'.ret \in {OK, EAGAIN}]_vars

\* Reading: the poll state K_POLL_STATE_SEM_AVAILABLE means that the count
\* is above 0. With CONFIG_POLL the property holds: only a give signals the
\* poll events. Before v4.5.0, k_sem_reset() gave the signal with the count
\* 0 (design observation 4 of the sem findings, fixed by a08e6b95976).
\* ``ZEP-SRS-5-22`` (draft) states the reset part: a reset does not report
\* the semaphore as available to poll waiters. The draft is on the reqmgmt
\* branch tkaestner/req/sem-reset-poll, not in the requirements yet. The
\* property gets it as a source when the draft is merged.
\* Without runtime checks and with invalid init arguments, a give can
\* violate it: the count wraps from UMax to 0 and the give signals with
\* the count 0 (sem finding 1, outside the condition of use AoU-SEM-NRC).
\* @kind action-property
\* @kconfig CONFIG_POLL
\* @source doc:kernel/services/polling
PollSignalMeansAvailable ==
    [][\A k \in DOMAIN obs'.calls :
         obs'.calls[k].fn = W!PollFn => obs'.calls[k].res > 0]_vars

\* Detector of the condition of use IsrWaits ("an ISR does not wait"): no
\* panic. This is not the evidence of 5-20 itself. 5-20 asks that a thread
\* or ISR can give and that an ISR can take with K_NO_WAIT. The evidence
\* is that the ISR actors have the steps Give and Take with K_NO_WAIT (the
\* interface of the model). NoPanic detects an ISR that waits.
\* @kind invariant
\* @source ZEP-SRS-5-20
NoPanic == S!NoPanic

\* Detector of the condition of use ReInit: no undefined behavior (an init
\* of a semaphore with waiters, finding P6-u).
\* @kind invariant
NoUndefined == S!NoUndefined

\* A give on o in the step.
GiveOn(o) == \E a \in Actors : Give(o, a)

\* Reading of 5-8 (the wait ends by a hand-over, the timeout or a reset): if
\* gives on o occur again and again and all threads have the same
\* priority, each waiting thread stops its wait. The premise of equal
\* priorities is part of the reading: with different priorities, a waiter
\* with a low priority can starve. This is the order of 5-14 (the gives go
\* to the waiter with the highest priority), not a violation of 5-8, which
\* has the hand-over as only one of the three ends.
\* @kind liveness
\* @source ZEP-SRS-5-8
WaiterServedIfGives ==
    \A o \in Objs :
        ([]<><<GiveOn(o)>>_vars /\ [](\A t, u \in Threads : prio[t] = prio[u])) =>
            \A t \in Threads : (pendedOn[t] = o) ~> (pendedOn[t] # o)

=============================================================================
