# kernel-tests

## Background

This study asks if the existing tests of a kernel object pass on a pinned Zephyr tree. There are two sources
of tests: the unit tests of the safety repo (`tests/kernel/unit/`) and the tests of the Zephyr tree
(`<tree>/zephyr/tests/`). The question is in `study.yaml`. The study has no experiments of its own. Its
sub-studies give the answer.

The kind of the study is `twister`. A run is a run of twister on the tests of a list file, on one pinned
Zephyr tree (`validation/trees/<tree>.yml`). The kind is a thin wrapper: the expectation is that each test
case passes. A skipped or filtered test case is a failed check, unless the list line allows it.

The consistency target of the kernel work is the release v4.5.0 of Zephyr. The base tree is the tree that the
unit tests were written for. A unit test that fails on another tree shows a drift of the code that the test
does not follow. The unit tests did not run on each tree before this study. Nothing showed such a drift.

## Sub-studies

- `sem`: the unit tests of `kernel/sem.c` and the semaphore tests of Zephyr.

## References

- `tests/kernel/unit/README.rst`: the unit tests.
- `st-sem/study.md`: the sub-study.
