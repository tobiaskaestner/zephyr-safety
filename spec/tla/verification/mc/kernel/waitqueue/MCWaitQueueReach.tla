-------------------------- MODULE MCWaitQueueReach --------------------------
(***************************************************************************)
(* The reachability probes of the model MCWaitQueue: each probe is the     *)
(* negation of a situation that the model must reach, and TLC must report  *)
(* each one as violated (the runs with expect: probes, one TLC run for     *)
(* each probe). The model itself has no probes, so a run of MCWaitQueue    *)
(* checks only its properties.                                             *)
(***************************************************************************)
EXTENDS MCWaitQueue

Reach_ThreeWaitOnOne    == \A o \in Objs : Cardinality(WQ!W(o)) < 3
Reach_TwoObjectsInUse   == ~(WQ!W(o1) # {} /\ WQ!W(o2) # {})
Reach_LateHigherIsFirst == ~(\E o \in Objs : \E a, b \in WQ!W(o) :
                                stamp[a] > stamp[b] /\ WQ!Best(o) = a)

=============================================================================
