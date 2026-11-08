------------------------------ MODULE MCKSemGen ------------------------------
(***************************************************************************)
(* The models of MCKSem for the generation of tests: the alias Gen prints  *)
(* the observation of each step and the state that a test can assert.      *)
(* scripts/tla/gen_ksem_tests.py runs TLC with the alias on each probe and *)
(* turns the counterexample into a test. The module adds no action and no  *)
(* property.                                                               *)
(***************************************************************************)
EXTENDS MCKSemReach

Gen == [obs     |-> obs,
        count   |-> [o \in MCSems |-> r[o].count],
        limit   |-> [o \in MCSems |-> r[o].limit],
        init    |-> [o \in MCSems |-> r[o].init],
        cur     |-> cur,
        tstate  |-> tstate,
        prio    |-> prio,
        pendedOn |-> pendedOn,
        swapRet |-> swapRet,
        tq      |-> tq]
=============================================================================
