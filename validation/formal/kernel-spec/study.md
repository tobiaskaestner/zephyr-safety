# kernel-spec

## Background

This study asks if the TLA+ spec of the kernel (`spec/tla`) is consistent, and if the code
conforms to it. The question is in `study.yaml`. The study has no experiments of its own. Its
sub-studies give the answer.

The kind of the study is `tlaplus`. A run is a run of TLC on the models of a list file, or the trace check of the recorded traces. The
result of a run counts only for a subject: the git trees of the paths that the experiment names
in `subject`.

## Sub-studies

- `design-properties`: does each run of the `mc.yaml` files below `spec/tla/verification/mc/` give its
  expected result, with the recorded number of states and depth?
- `reproducibility`: does a second run of the same list give the same result?
- `code-conformance`: is each recorded trace of the sem unit tests a behavior that the spec `KSem`
  allows, or a trace that we expect to be rejected?

## References

- `st-design-properties/study.md`, `st-reproducibility/study.md`, `st-code-conformance/study.md`: the sub-studies.
- `scripts/tla/TOOLS.rst`: the tools and the rules for evidence.
