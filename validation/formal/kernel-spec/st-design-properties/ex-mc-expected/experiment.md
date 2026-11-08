# mc-expected

TLC runs each run of the set `expected` of the `mc.yaml` files below `spec/tla/verification/mc/` once, with one
worker and `-fp 0`. Before the models, the job runs the selftest of TLC (`scripts/tla/selftest/mc.yaml`).

## Points

One point for each run of the set. The id of a point is `<module>:<config>`, for example
`MCKSem:default`. The kind reads the points from the list file. Do not copy them here.

## Values

A check reads these values of a point: `verdict` (the result of TLC, for example `pass` or
`fail:Inv_X`), `expected`, `states`, `depth`, `seconds` and `evidence`.

## Subject

The paths of `subject` in `experiment.yaml` are the paths that the result depends on. The
paths of `tools` are the tools.
