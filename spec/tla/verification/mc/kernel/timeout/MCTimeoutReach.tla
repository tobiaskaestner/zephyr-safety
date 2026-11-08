--------------------------- MODULE MCTimeoutReach ---------------------------
(***************************************************************************)
(* The reachability probes of the model MCTimeout: each probe is the       *)
(* negation of a situation that the model must reach, and TLC must report  *)
(* each one as violated (the runs with expect: probes, one TLC run for     *)
(* each probe). The model itself has no probes, so a run of MCTimeout      *)
(* checks only its properties.                                             *)
(***************************************************************************)
EXTENDS MCTimeout

\* The worst case of the list: an insertion that walks over all entries.
Reach_DlistWorstCase == ~(tqCost.op = "insert" /\ tqCost.n = 2 /\ tqCost.cost = 2)
\* Each entry can expire first.
Reach_LastArmedFirst == ~(Len(tq) = 3 /\ tq[1] = e3)
\* One step cancels three entries.
Reach_CancelThree    == ~(tqCost.op = "cancel_set" /\ tqCost.n = 3 /\ tqCost.cost >= 3)
\* The heap becomes full.
Reach_HeapFull       == ~TO!Full
=============================================================================
