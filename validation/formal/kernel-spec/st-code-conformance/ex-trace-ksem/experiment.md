# trace-ksem

The trace check runs TLC on `spec/tla/verification/trace/KSemTrace.tla` once for each recorded trace of the sem
unit tests (`spec/tla/verification/trace/ksem`), with one worker and `-fp 0`. Before the traces, the run does
the selftest of TLC (`scripts/tla/selftest/mc.yaml`).

## Points

One point for each line of `spec/tla/verification/trace/expected.txt`. The id of a point is `<config>:<test>`,
for example `default:test_give_increments_count`. The kind reads the points from the list file.
Do not copy them here. A trace that the list does not name has the expected verdict `(none)`,
so it fails the line check of the run.

## Values

A check reads these values of a point: `verdict` (the verdict of the trace check: `accept`,
`reject`, `fail:<Name>`, `empty` or `out-of-range`), `expected`, `states` (the distinct states of
the TLC run), `depth`, `events` (the steps of the trace), `seconds` and `evidence`.

## Subject

The paths of `subject` in `experiment.yaml` are the paths that the result depends on. The
paths of `tools` are the tools.
