# sem-reach

The same runs as `sem-step`, built with `-DKSEM_REACH`. The harness then has vacuity probes: properties that
must fail, because they show that a code path is reachable.

## Points

One point for each line of `configs.txt`, with the ids and the axes of `sem-step`. The probes of each
configuration are in `reach.txt`. A configuration lists only the probes that it does not exclude (for
example the start state with the runtime checks has no count above the limit).

## Values

A check reads the values of `sem-step`, and `probes_expected` (the probes of the configuration),
`probes_reached` (the probes that failed), `probes_missing` (expected, but they hold: the path is not
reached) and `probes_extra` (they failed, but the configuration excludes them). The failed set `failed`
does not contain the probes.

## Subject

See `sem-step`. The list `reach.txt` is also in the subject.

The subject has `review.yaml` and the modules `KSem`, `Waitable` and `Scheduler`. A run is evidence only if an
entry of `review.yaml` covers the files of the run (decision D38).
