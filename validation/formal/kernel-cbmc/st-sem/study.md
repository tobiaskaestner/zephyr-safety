# sem

## Background

CBMC examines `z_impl_k_sem_give()` and `z_impl_k_sem_take()` of the real `kernel/sem.c` for all
inputs. For each execution, the abstract state at the lock, the abstract state at the release and the
calls must be a step of the model. The harness is `tests/kernel/unit/sem/cbmc/ksem_harness.c`. The
README of that folder has the details. A run is evidence only if a person reviewed the predicate at the
content of the run (decision D38). The record is `tests/kernel/unit/sem/cbmc/review.yaml`. Until it has an
entry that matches the files of a run, each run is not evidence, with the reason "the predicate is not
reviewed at this version". A study without an evidence run has no verdict from its checks. The three
experiments name `review.yaml` and the three TLA+ modules in their `subject`, so a change makes the older runs
historical.

## Experiments

- `sem-step`: the 16 configurations (give and take; CONFIG_POLL on and off; LP64 and ILP32; with and
  without the runtime checks). The set of failed properties is the expected set.
- `sem-reach`: the same configurations with the vacuity probes. Each probe of a configuration must
  be reached, and no other one.
- `sem-mutants`: 26 code mutants of `kernel/sem.c`. A mutant is killed if the set of failed properties
  differs from the original in at least one configuration.

Each experiment can run on the trees that its `experiment.yaml` names. The first tree is the tree of
the design: the release `zephyr-v4.5.0`, the target of the consistency work. The old base
`ws-safety-770fdef` stays for the history. On another tree (`ws-up`) the difference to the first tree shows
the drift of the code.

## References

- `hypotheses.yaml`: the claims of the study.
