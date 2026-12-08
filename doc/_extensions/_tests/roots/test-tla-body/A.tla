---- MODULE A ----
(* The module A. *)
EXTENDS Naturals

-----------------------------------------------------------------------------
(* Constants and variables *)

CONSTANT N
VARIABLE x

\* N is a number.
ASSUME N \in Nat

\* The numbers, as an instance.
Num == INSTANCE Naturals

-----------------------------------------------------------------------------
(* Queries. The queries of A. *)

\* x is above N.
Above == x > N
====
