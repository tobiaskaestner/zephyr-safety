---------------------------- MODULE MCKSemReach -----------------------------
(***************************************************************************)
(* The reachability probes of the model MCKSem: each probe is the negation *)
(* of a situation that the model must reach, and TLC must report each one  *)
(* as violated (the runs with expect: probes, one TLC run for each probe). *)
(* The model itself has no probes, so a run of MCKSem checks only its      *)
(* properties.                                                             *)
(***************************************************************************)
EXTENDS MCKSem

Reach_AllThreadsWait   == ~(\A t \in MCThreads : pendedOn[t] = s1)
Reach_IsrGivesToWaiter == ~(obs.actor = i1 /\ obs.op = "give" /\ obs.woken # {})
Reach_IsrTakeBusy      == ~(obs.actor = i1 /\ obs.op = "take" /\ obs.ret = K!EBUSY)
Reach_ResetWakesTwo    == ~(obs.op = "flush" /\ Cardinality(obs.woken) >= 2)
Reach_TimeoutReturns   == ~(obs.op = "resume" /\ obs.ret = K!EAGAIN /\ tqCost.op = "expire")
Reach_ReturnEagain     == ~(obs.op = "resume" /\ obs.ret = K!EAGAIN)
Reach_ReturnOk         == ~(obs.op = "resume" /\ obs.ret = K!OK)
Reach_GiveAtLimit      == ~(obs.op = "give" /\ obs.woken = {} /\ r[s1].count = r[s1].limit
                            /\ r[s1].limit = 2)
Reach_InitRejected     == ~(obs.op = "init" /\ obs.ret = K!EINVAL)
Reach_WokenPreempts    == ~(obs.op = "give" /\ obs.woken # {} /\ cur[c1] \in obs.woken)
\* With CONFIG_POLL: a give signals the poll events, and a polling thread
\* becomes ready (the release is z_reschedule()).
Reach_PollResched      == ~(obs.op = "give" /\ obs.woken = {} /\ Len(obs.calls) = 4
                            /\ obs.calls[4].fn = "z_reschedule")
=============================================================================
