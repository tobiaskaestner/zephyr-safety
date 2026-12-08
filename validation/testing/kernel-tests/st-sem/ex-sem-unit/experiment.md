# sem-unit

Twister builds and runs each scenario of `tests/kernel/unit/sem` on the platform `unit_testing`, with
`-x=ZEPHYR_MODULES=<safety repo>`. A run is for one pinned Zephyr tree. The unit tests use the real
`kernel/sem.c` of that tree.

## Points

One point for each line of `tests.txt`. The id of a point is `<scenario>@<platform>`, for example
`kernel.unit.sem.poll@unit_testing`. The kind reads the points from the list file. Do not copy them here.
The axes are `root` (safety), `path`, `scenario` and `platform`.

## Values

A check reads these values of a point: `status` (the status of the scenario in `twister.json`), `bad` (the
number of test cases that are not passed), `bad_cases` (their names, `-` for none), `cases`, `passed`,
`failed`, `error`, `skipped`, `filtered`, `reason`, `build_time`, `execution_time`, `zephyr_version`,
`toolchain`, `exit` (the exit status of twister) and `evidence`. The generated check of a line is
`bad == 0`.

## Subject

The paths of `subject` in `experiment.yaml` are the paths that the result depends on. The paths of `tools`
are the tools.
