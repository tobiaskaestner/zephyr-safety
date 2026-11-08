# code-conformance

## Background

The unit tests of `kernel/sem.c` (`tests/kernel/unit/sem`) run with a trace hook. The hook writes
one line for each call of the semaphore API and for each call of a fake of the scheduler. The
files of these traces are in `spec/tla/verification/trace/ksem/<config>/<test>.ndjson`. The trace check
(`scripts/tla/check_traces.py`) runs TLC on `spec/tla/verification/trace/KSemTrace.tla` for each file. TLC
looks for a behavior of `KSem` that matches all steps of the trace. The result is one verdict for
each trace: `accept`, `reject`, `fail:<Name>`, `empty` or `out-of-range`.

The list `spec/tla/verification/trace/expected.txt` gives the expected verdict of each trace. Some traces are
rejected on purpose (see the comments in the list).

## Experiments

- `trace-ksem`: the trace check on all traces, one worker, after the selftest of TLC. The kind
  makes one check for each line of the list: the verdict equals the expected verdict. They are in
  the hypothesis `trace-ksem-generated` of the built study. Do not write them again in
  `hypotheses.yaml`.

## Limits

The traces are records of the code at the time of `check_traces.py record`. A change of the code
or of the tests is visible only after a new record. The trace check does not run the code.

## References

- `ex-trace-ksem/experiment.md`
- `spec/tla/verification/trace/README.rst`: the trace check and its verdicts.
- `scripts/tla/TOOLS.rst`: the rules for evidence (one worker, pinned jar, selftest).
