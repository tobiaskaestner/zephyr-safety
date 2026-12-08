# sem-mutants

`mutants.py` changes `kernel/sem.c` of the tree (a text pattern for each mutant) and runs the harness in the 8
configurations of the function of the mutant. A mutant is killed if the set of failed properties differs from
the set of the original in at least one configuration.

## Points

One point for each mutant of `mutants.txt`. The id is the name of the mutant, for example `give_cap16`. The
axis is `fn` (give or take: the harness function that must kill the mutant).

## Values

A check reads these values: `verdict` (killed, survived or not-applicable: a pattern does not match the
`sem.c` of the tree), `expected` (the verdict of the list), `killed_in` (the number of configurations that
kill it), `configs`, `seconds` and `evidence`.

## Subject

See `sem-step`. The files `mutants.txt` and `mutants.py` are also in the subject.

The subject has `review.yaml` and the modules `KSem`, `Waitable` and `Scheduler`. A run is evidence only if an
entry of `review.yaml` covers the files of the run (decision D38).
