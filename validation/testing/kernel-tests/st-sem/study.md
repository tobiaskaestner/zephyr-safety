# sem

## Background

The unit tests of `kernel/sem.c` are in `tests/kernel/unit/sem` of the safety repo. They run on the
platform `unit_testing`. The Zephyr tree has its own semaphore tests in `tests/kernel/semaphore`.

Each experiment runs a list of test scenarios on one pinned tree. The first tree of an experiment is the
tree of the design: the tests were made for it.

## Experiments

- `sem-unit`: the 16 scenarios of the unit tests (`testcase.yaml` of `tests/kernel/unit/sem`) on
  `unit_testing`. Four of them (`gen*`) also run the tests that `scripts/tla/gen_ksem_tests.py` made
  from the behaviors of the model `KSem`.
- `sem-zephyr`: the scenario `kernel.semaphore` of `tests/kernel/semaphore/semaphore` of the tree, on
  `native_sim`. The scenario of `sys_sem` needs a platform with userspace that the lab cannot build.

## Trees

- `zephyr-v4.5.0`: the release that is the target of the consistency work. It is the tree of the design:
  the unit tests follow it, and all tests pass here. Four commits between the old base and this release
  change what the unit tests see: `a08e6b95976` (`k_sem_reset()` does not signal pollers),
  `f262a733495` (object types are built at build time), `e6161ef3ad2` (the assert hook is
  `zassert_post_action()`, and `CONFIG_ASSERT` does not enable `CONFIG_SPIN_VALIDATE`) and `4d042d31032`
  (striped semaphore locks, only with SMP and `CONFIG_SEM_LOCK_STRIPES > 1`, default 1).
- `ws-safety-770fdef`: the old base tree. The unit tests do not pass here any more: they follow v4.5.0.
  Results on this tree are history. The failure is the signal of the drift.
- `ws-up`: upstream main. It moves. It tests that the drift detection works. Its `kernel/sem.c` is equal to
  the one of v4.5.0.

## References

- `hypotheses.yaml`: the claims of the study.
