# kernel-cbmc

## Background

This study asks if the code of a kernel object conforms to its TLA+ model (`spec/tla/kernel`)
for all inputs of the function. The tool is CBMC (bounded model checker for C). The question is
in `study.yaml`. The study has no experiments of its own. Its sub-studies give the answer.

The kind of the study is `cbmc`. A run is a run of CBMC on the harness of the object, in the
configurations of a list file, on one pinned Zephyr tree (`validation/trees/<tree>.yml`). The
result of a run counts only for a subject: the git trees of the paths that the experiment names in
`subject`, and the Zephyr commit that the run records.

## Sub-studies

- `sem`: `z_impl_k_sem_give()` and `z_impl_k_sem_take()` of `kernel/sem.c` against the actions
  `Give` and `Take` of `spec/tla/kernel/KSem.tla`.

## References

- `tests/kernel/unit/sem/cbmc/README.rst`: the harness, the predicate and the status of its review.
- `st-sem/study.md`: the sub-study.
