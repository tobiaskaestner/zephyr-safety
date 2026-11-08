-------------------------- MODULE MCSchedulerReach --------------------------
(***************************************************************************)
(* The reachability probes of the model MCScheduler: each probe is the     *)
(* negation of a situation that the model must reach, and TLC must report  *)
(* each one as violated (the runs with expect: probes, one TLC run for     *)
(* each probe). The model itself has no probes, so a run of MCScheduler    *)
(* checks only its properties.                                             *)
(***************************************************************************)
EXTENDS MCScheduler

\* A woken thread preempts its waker and returns the value of the waker.
Reach_WokenRunsWithOk ==
    ~(\E c \in MCCPUS : cur[c] \in Threads /\ swapRet[cur[c]] = Sched!OK)
\* A thread returns -EAGAIN after its timeout.
Reach_TimeoutRuns ==
    ~(\E c \in MCCPUS : cur[c] \in Threads /\ swapRet[cur[c]] = Sched!EAGAIN
                        /\ tqCost.op = "expire")
\* A cooperative thread keeps the CPU while a thread with a higher priority
\* is ready.
Reach_CoopKeepsCpu ==
    ~(\E c \in MCCPUS, t \in Threads :
        /\ cur[c] \in Threads
        /\ Sched!Cooperative(prio[cur[c]])
        /\ tstate[t] = "ready" /\ ~Sched!Running(t)
        /\ prio[t] > prio[cur[c]])
\* All threads wait: the idle thread runs.
Reach_AllWait == ~(\A t \in Threads : tstate[t] = "pending")
\* All waiters of o2 are woken in one step.
Reach_WakeAllTwo == ~(tqCost.op = "cancel_set" /\ tqCost.cost = 2)
\* Two CPUs run a thread (configuration smp).
Reach_TwoRun == ~(\A c \in MCCPUS : cur[c] \in Threads)
\* arch_swap(): an ISR runs in the gap before PendSV and makes a thread
\* ready (configuration pendsv).
Reach_IsrInGap ==
    ~(\E c \in MCCPUS :
        pendsv[c] /\ cur[c] \in Threads /\ tstate[cur[c]] = "ready" /\ swapRet[cur[c]] = Sched!OK)
\* An outer interrupt lock with two nested calls (configuration
\* lock).
Reach_NestedLock == ~(\E c \in MCCPUS : irqNest[c] = 2)
\* A thread wakes a waiter with a higher priority under an outer lock, and
\* keeps the CPU (configuration lock).
Reach_WakeUnderLock ==
    ~(\E c \in MCCPUS :
        /\ irqNest[c] > 0
        /\ cur[c] \in Threads
        /\ \E t \in Threads : tstate[t] = "ready" /\ prio[t] > prio[cur[c]])
\* Round B (configuration b): a thread that a msgq or mailbox wake
\* ended keeps the data that it wrote before its wait (P1). The other
\* wakes give NoD.
Reach_WaiterDataKept ==
    ~(\E t \in Threads : tstate[t] = "ready" /\ swapRet[t] = Sched!OK /\ swapData[t] = d1)
\* A thread returns -EAGAIN after its timeout and still has the data that
\* it wrote before the wait (P1: no step resets the swap data).
Reach_TimeoutKeepsData ==
    ~(\E c \in MCCPUS : cur[c] \in Threads /\ swapRet[cur[c]] = Sched!EAGAIN
                        /\ swapData[cur[c]] = d1 /\ tqCost.op = "expire")
\* z_unpend_all() wakes two timed waiters in one step: they keep -EAGAIN
\* and their swap data (WakeAll in this model gives NoD, the mailbox walk
\* wakes one waiter).
Reach_UnpendAllTwo ==
    ~(/\ tqCost.op = "cancel_set" /\ tqCost.cost = 2
      /\ \E a, b \in Threads : a # b
           /\ tstate[a] = "ready" /\ tstate[b] = "ready"
           /\ swapRet[a] = Sched!EAGAIN /\ swapRet[b] = Sched!EAGAIN
           /\ swapData[a] = d1)
\* A joiner is ready with the return value 0 after the abort (configuration
\* join).
Reach_JoinerWoken ==
    ~(\E t \in Threads : tstate[t] = "dead" /\ \E u \in Threads : u # t /\ tstate[u] = "ready"
                                                  /\ swapRet[u] = Sched!OK)
=============================================================================
