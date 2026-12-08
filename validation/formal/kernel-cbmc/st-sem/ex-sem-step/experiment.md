# sem-step

CBMC runs `harness_give` or `harness_take` of `tests/kernel/unit/sem/cbmc/ksem_harness.c` once for each
line of `configs.txt`. The CBMC runs are a part of the Zephyr build of the unit test application
(`CONFIG_KERNEL_UNIT_CBMC`, `kernel_unit_cbmc()` in `cmake/modules/kernel_unit.cmake`). One twister run in build-only mode
for the scenarios `kernel.unit.sem.cbmc.<poll>.<model>` makes the results of all points. The harness gets the
compile flags of the unit test binary from the build. A run is for one pinned Zephyr tree.

## Points

One point for each line of the list. The id of a point is `<fn>-<poll>-<model>-<rtc>`, for example
`give-poll-lp64-rtc`. The kind reads the points from the list file. Do not copy them here. The axes are
`fn` (give or take), `poll` (CONFIG_POLL on or off), `model` (the data model: lp64 or ilp32) and `rtc`
(with or without the runtime checks as the assumption on the start state).

## Values

A check reads these values of a point: `verdict` (pass if no property failed, else fail), `failed` (the
failed properties, sorted, `-` for none), `expected` (the failed set of the list), `failures`,
`properties` (the number that hold), `exit` (0 if exactly the expected properties fail, as the adapter reads
`cbmc.json`; else 1, or the exit status of CBMC if it is not 0 or 10), `seconds` and `evidence`.

## Subject

`review.yaml` and the modules `KSem`, `Waitable` and `Scheduler` are in the subject. A run is evidence only if
an entry of `review.yaml` covers the files of the run (decision D38).

The paths of `subject` in `experiment.yaml` are the paths that the result depends on. The paths of
`tools` are the tools.
