------------------------------- MODULE MCA -------------------------------
(* The model of Lib. *)
EXTENDS Naturals

VARIABLE x

L == INSTANCE Lib

\* The initial state.
Init == x = 0

\* The counter counts.
Next == x' = x + 1

\* The behaviors.
Spec == Init /\ [][Next]_x

\* The counter is a natural number.
Inv_TypeOK == x \in Nat

\* The invariant of Lib.
Inv_Small == L!Small
==========================================================================
