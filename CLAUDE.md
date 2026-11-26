# Zephyr Safety Workspace — Claude Context

## Purpose

This is a Zephyr RTOS safety workspace (`ws-safety/safety`) for exploratory work toward IEC 61508
compliance. The goal is full traceability from **requirements → design → tests** for kernel
subsystems, starting with the **queue** implementation. The intended output is a set of formal
documents (API spec, detailed design, test specification) that can satisfy a safety auditor.

## Workspace Layout

```
/wrk/z/ws-safety/
├── safety/              ← this repo (you are here)
│   └── doc/             ← Sphinx + Doxygen documentation sources
├── zephyr/              ← Zephyr kernel source (branch: topic-safety-tskr from tiacsys fork)
├── doc/reqmgmt/         ← StrictDoc requirements (separate git project)
├── tools/zdocs/         ← the documentation engine (west project, Zephyr module)
└── bdoc-zdocs/          ← CMake build output on zdocs
```

## Two Distinct Kernel Objects — Do Not Conflate

| Object | Header | Implementation | Purpose |
|---|---|---|---|
| `k_queue` | `include/zephyr/kernel/queue.h_` | `kernel/queue.c` | Internal base object; `k_fifo` and `k_lifo` are thin wrappers around it |
| `k_msgq` | `include/zephyr/kernel/msg_q.h` | `kernel/msg_q.c` | Message queue — a completely separate kernel object; **not in scope here** |

The current focus is `k_queue` / `k_fifo` / `k_lifo`. The detailed-design doxyfile was
historically pointing at `msg_q` files by mistake — that is a known WIP issue.

## Requirements Structure

Requirements live in `../doc/reqmgmt/docs/software_requirements/` as StrictDoc `.sdoc` files.
Relevant chapters for the queue scope:

| File | Prefix | Subject |
|---|---|---|
| `queues.sdoc` | `ZEP-SRS-20-*` | `k_queue` base object |
| `lifos.sdoc` | `ZEP-SRS-23-*` | `k_lifo` wrapper |
| `fifos.sdoc` | `ZEP-SRS-24-*` | `k_fifo` wrapper |

`ZEP-SRS-21-*` is condition variables — unrelated. `ZEP-SRS-22-*` is intentionally absent.
`ZEP-SRS-15-*` (`data_passing.sdoc`) is an older/separate data-passing chapter, not the primary
queue requirements.

Requirement UIDs are uppercase, exactly as authored in StrictDoc (`ZEP-SRS-20-6`), everywhere:
need ids, Doxygen links and cross-references. Sources link to them with Doxygen's native
commands, **one UID per command** — `@verifies ZEP-SRS-20-6` on a test case,
`@satisfies ZEP-SRS-20-6` on an API. A second UID on the same line silently becomes link
text (deferred issue 003). In RST, reference a requirement as a need: `:need:`ZEP-SRS-20-6``.
A UID no requirement defines fails the build (zdocs' stage-2 Doxygen warning gate).

## Documentation Build System

The docset is a consumer of the **zdocs** engine (`../tools/zdocs`, declared in `west.yml`
and discovered as a Zephyr module). `doc/CMakeLists.txt` sets the `ZDOCS_*` consumer
contract and calls `add_docs_from_registry()`; every document is declared once in
`doc/documents.yaml`, which drives build targets, intersphinx, Doxygen `TAGFILES`, nav
groups and needs imports. Shared sphinx-needs vocabulary lives in `doc/needs_config.toml`.
Each `doc/<document>/conf.py` is a thin shim around `zdocs_conf.configure()`.

Build directory: `../bdoc-zdocs`.

### Build Targets

A document's registry id is its target stem and deploy path:
`<id>-<builder>` → `deploy/<builder>/<id>/`; Doxygen XML goes to `deploy/xml/<id>/`.

| Document id | Kind | Content |
|---|---|---|
| `requirements` | Sphinx + sphinx-needs | One `req` need per StrictDoc requirement, generated (see below) |
| `architecture` | Sphinx + sphinx-needs | Arc42-style architecture document; one `design` need per `.. design::` block in zephyr `doc/kernel` (generated), and one `impl` need per kernel-internal `@satisfies` symbol (`symbolneeds::`, from the detailed design) |
| `test-specification` | Sphinx + sphinx-needs | Test spec |
| `test-report` | Sphinx + sphinx-needs | Test report |
| `api-documentation` | Sphinx + Breathe + sphinx-needs | API doc consuming Doxygen XML; one `impl` need per `@satisfies` symbol (`symbolneeds::`) |
| `dox-zephyr` | Doxygen | Full kernel API docs |
| `dox-zephyr-safety-api` | Doxygen | Safety-scope public API |
| `dox-zephyr-safety-detailed-design` | Doxygen | Internal design |
| `dox-zephyr-safety-testspec` | Doxygen | Test suite docs, parsed by `testmodule::` |
| `dox-requirements` | Doxygen | Generated `\requirement` blocks; hidden (`internal` group). Its tag file makes `\verifies`/`\satisfies` resolve |
| `safety-committee` | Sphinx | Governance |
| `independent-safety-assessment` | Sphinx | Governance: the ISA findings (IEC 61508-3 Route 3S), from `../doc/isa_zephyr` |

The build is two-stage. `doc-index` builds every document's stage-1 index (objects.inv,
tag files, needs.json); every `<id>-html` depends on **all** of them, so build
`doc-index` first. `doc-check` validates the deploy tree and the xref smoke page;
`testspec-check` checks that every ZTEST in `doc/test-scope.yaml` is in the built test
specification. `all-docs` runs both after its build.

```sh
cmake -S doc -B ../bdoc-zdocs \
  -DZDOCS_TWISTER_OUT=$PWD/../twister-out-b4b -DZDOCS_COVERAGE_OUT=$PWD/../twister-out-cov-subset
cmake --build ../bdoc-zdocs --target doc-index
cmake --build ../bdoc-zdocs --target test-specification-html test-report-html
cmake --build ../bdoc-zdocs --target doc-check testspec-check
```

### Doxygen Configuration

Templates: `doc/dox/*/Doxyfile.in`. zdocs expands them and then **appends** the keys it
owns (output paths, XML, tag files, `TAGFILES`, theme, header/footer, logo), so those must
not be set in the templates — they would be silently overridden.

| Doxyfile | `INPUT` sources |
|---|---|
| `dox-zephyr-safety-api` | `mainpage.md`, `_doxygen/safety-api-groups.dox`, `kernel.h` and every other public header with a `@satisfies` (irq, fatal, mem_domain, sleep, spinlock, syscall, device, init, logging, pm, atomic, ring buffer, tracing, …). `EXCLUDE_SYMBOLS` is generated (`_scripts/api_exclude_symbols.py`): every internal name but the ones with a `@satisfies`, which the header filter (`--api-internals`) marks "Internal" |
| `dox-zephyr-safety-detailed-design` | `mainpage.md`, `_doxygen/safety-api-groups.dox`, `queue.h_`, `kernel/queue.c`, every `kernel/` file and internal header with a `@satisfies` |
| `dox-zephyr-safety-testspec` | `mainpage.md`, `groups.dox`, the generated groups `.dox`, each in-scope module's `src/` (from `doc/test-scope.yaml`) |
| `dox-zephyr` | the full upstream Zephyr API plus the generated `requirements.dox` — `crossref: false`, a stand-alone reference that no safety document links into |
| `dox-requirements` | the generated `requirements.dox` only |

### Requirements generation

The `requirements-gen` target in `doc/CMakeLists.txt` runs `strictdoc export --formats json`
over `../doc/reqmgmt`, then Zephyr's own `doc/_scripts/gen_requirements.py` — **unchanged,
from the zephyr tree** — which writes `requirements-gen/rst/generated/*.rst` (`.. req::`
needs, copied into the `requirements` document by its `conf.py`) and
`requirements-gen/dox/requirements.dox` (`\requirement` blocks). The need vocabulary is the
generator's: type `req`, link `trace`, fields `rtype`/`component` (`needs_config.toml`).

`doc/_doxygen/safety-api-groups.dox` holds the API group hierarchy stubs (kept here, not
inline in source, so the upstream source tree stays clean and rebasing is easier).

### Breathe Integration (Sphinx ↔ Doxygen)

Sphinx documents pull rendered content from doxygen XML via Breathe directives:
```rst
.. doxygengroup:: queue_apis
   :members:
```
Example: `doc/specification/api-documentation/queue_apis.rst` → `dox-zephyr-safety-api` XML.

## Traceability Chain

```
StrictDoc (.sdoc)  ─ requirements-gen ─►  requirements-html (req needs)
  ZEP-SRS-20-* / 23-* / 24-*              dox-requirements   (\requirement, tag file)

        ↕  @verifies / @satisfies (native Doxygen), one UID per command

Doxygen @defgroup/@ingroup    api-documentation-html        (public API; impl needs)
  kernel.h (@satisfies)       dox-zephyr-safety-api
  queue.h_, queue.c           dox-zephyr-safety-detailed-design (internal design)

Doxygen @defgroup/@ingroup    test-specification-html       (test spec; test_case needs)
  tests/kernel/*/src/*.c      dox-zephyr-safety-testspec
  (@verifies)                 test-report-html              (test_result needs)
```

All four sphinx-needs documents publish `needs.json` and import each other's, so every
link renders on both ends. A requirement's page (default layout) lists **verified by**
(`TSPEC-*` test cases), **satisfied by** (`IMPL-<symbol>` needs) and **covered by**
(`TR-*` results).

- **satisfies**: `specification/api-documentation/satisfied-requirements.rst` runs zdocs'
  `.. symbolneeds::` (registry `symbol_needs: {doxygen_source: dox-zephyr-safety-api}`),
  one `impl` need `IMPL-<symbol>` per API symbol with a `@satisfies`, sectioned by API
  group, linked `satisfies` to the requirement.
- **fulfills**: the `design-gen` target (`_scripts/design_gen.py`) scans zephyr's
  `doc/kernel` for `.. design:: DESIGN-<NAME> <Caption>` blocks (`:fulfills:` UIDs) and
  writes one `design` need per block into the architecture document
  (`generated/design_elements.rst`), with the block's source file, line and a link to it
  at the zephyr HEAD. It fails on a UID the StrictDoc export lacks; `design-check`
  (POST_BUILD of `all-docs`) checks one need per block and prints the gap numbers
  (`specification/architecture/design_coverage.rst` renders them).
  The kernel internals get the same from the detailed design: the architecture document's
  `detailed-design-symbols.rst` (registry `symbol_needs: {doxygen_source:
  dox-zephyr-safety-detailed-design}`). The `_* z_* Z_*` exclusion is the API's only (less
  the internals with a `@satisfies`); a symbol the API documents is deferred to it by the
  detailed design (tag file), so each symbol is one need. A `@satisfies` in a group or file
  block or on a struct is the compound's: need `IMPL-<kind>-<name>` (zdocs symbolneeds).
  A doc comment with a `@satisfies` in a not-taken `#if` branch opens the conditional (Kconfig
  filter). `_scripts/satisfies_check.py` (`satisfies-check`, POST_BUILD of `all-docs`) fails
  on a `@satisfies` that lands on no impl need or on two; findings let through on purpose
  would go in `doc/satisfies-accepted.yaml`, which is empty since 2026-11-26.
- **verifies**: `testmodule::` on the generated per-module spec pages, one `test_case` need
  per ZTEST (id `TSPEC-*` from `@testid`).
- **results**: the generated per-module report pages run
  `.. testreport:: twister_report.xml` with `:path: <module dir>` — results are selected
  by the test directory twister records in `twister.json`, not by scenario prefix (a
  prefix put e.g. timer_api's `kernel.timer` results on timer_error_case's page too).
  A parameterized test's values (`fn[inst/N]`) fold into its one aggregate result.
- **depends_on**: `_scripts/doxygen_filter_kconfig.py` turns a test's (or symbol's)
  enclosing Kconfig `#if` into `@kconfig_depends`, and for a test also the Kconfig
  conditions its body calls `ztest_test_skip()` under (`if (!IS_ENABLED(CONFIG_X))`, a skip
  in an in-body `#else`), negated; run-time skip conditions are not guessed at
  (`--list-skips` lists every skip call and its outcome). zdocs sets the string field
  `depends_on` (conditions joined with `"; "`) and a "Depends on" line in the need body.
  The test spec's layout shows it.
- **depends_met / skip_class** (test report): zdocs evaluates a result's case `depends_on`
  against the `.config` twister kept for that build
  (`<out>/<board>/zephyr_gnu/<test path>/<scenario>/zephyr/.config`) into `depends_met`
  (`yes` / `no` / `n/a`; `n/a` for no condition, no `.config`, or a condition outside
  `CONFIG_X` / `defined()` / `!` / `&&` / `||`, which also warns once per case and
  condition). Each skipped result gets `skip_class`: `config` (ztest skip, `depends_met`
  `no`), `platform` (RAM overflow, filtered by platform), `build-only`, `unexplained`.
  Both are string fields in `needs_config.toml`; the result layout shows them.
  `verification/test-report/skips.rst` has the counts per class and board (`skipclasscounts::`,
  `_extensions/skip_classes.py`), the unexplained skips by module and the results that ran
  although their `depends_on` was false.
- **Coverage adequacy** (test report, `verification/test-report/adequacy.rst`): the zdocs `testcoverage`
  directive reads a per-test coverage run (`-DZDOCS_COVERAGE_OUT=<dir>`: `twister.json`,
  `coverage/test_matrix.json`, `zephyr.sha`). This run is not the run of the test results
  (`ZDOCS_TWISTER_OUT`). It emits one `adequacy` need per requirement that has a verifying case in
  the run: id `ADQ-<run>/<req>`, link `assesses` ("assessed by" on the requirement), fields
  `verdict`, `evidence`, `coverage_run`, `judged_symbols`, `symbol_hits`, layout `zdocs_adequacy`
  (conf.py). The run name is set on the page (`:run: twister-cov-full-run`), because it is part
  of every id; change it together with `-DZDOCS_COVERAGE_OUT`. The
  verdict is `true` if the own verifying tests run a body (`z_impl_`, `z_vrfy_`, plain, header
  `static inline`) of each satisfying symbol, read at the run commit. The files searched for
  bodies are `testcoverage_impl_files` in the test report's conf.py: Anas's set plus
  `kernel/include/*.h` and the public headers with a `@satisfies`. A macro has no body, so
  every LIFO/FIFO requirement and every `K_*_DEFINE` requirement reads `unresolved`.
- **Traceability views** (requirements document, `specification/requirements/traceability/`): pie charts
  and counts per layer (verified, satisfied, designed, adequacy verdicts), requirement ×
  implementation, the hierarchy from system to software requirements with its gaps, and one row
  per component. The component rows come from `_scripts/component_gen.py` (`component-gen`,
  after `requirements-gen`); each cell is a `need_count`, so Sphinx counts. A `need_count`
  filter has no `needs` mapping (a `needtable` filter has one), so the adequacy column selects
  adequacy needs by the id prefix of their requirement (one `ZEP-SRS-<n>` per component).

Each Doxygen project's `REQ_TRACEABILITY_INFO` shows only its own gap list on its
requirements page: the API `UNSATISFIED_ONLY`, the testspec `UNVERIFIED_ONLY`, the detailed
design `NO`. A Doxygen gap list sees one project only: the API's "unsatisfied" list still
names the requirements only kernel internals satisfy. The requirement pages (sphinx-needs)
see both.

### Doxygen Group Hierarchy

**API groups** (defined in `doc/_doxygen/safety-api-groups.dox` and `queue.h_`):
```
kernel_apis
  └── queue_apis
```

**Test groups** (root and procedure groups in `doc/dox/zephyr-safety-testspec/groups.dox`; area, module and suite groups generated from `doc/test-scope.yaml`):
```
all_tests
  └── tests_kernel_queue            (area: upstream Zephyr's own group, "Queue tests")
        └── kernel_queue_module     (the group `testmodule::` is pointed at)
              ├── kernel_queue_module__queue_api       (one per ZTEST_SUITE, generated)
              ├── kernel_queue_module__queue_api_1cpu
              └── queue_procedures
```

The testspec's macro expansion makes each `ZTEST(suite, fn)` land in its suite group
(`ZTEST_SUITE` itself expands to nothing). `doc/_scripts/testspec_scope.py` generates the
area, module and suite groups on every build; a group the sources define by hand wins.
The area group **is upstream's** per-area test group: its id defaults to Zephyr's
`tests_<path>` naming (`tests/kernel/fifo` → `tests_kernel_fifo`), and areas still on the
older `kernel_<area>_tests` name (today semaphore, stack) set `group:` in
`doc/test-scope.yaml` — drop that key once upstream renames the group. Upstream defines every
in-scope area group itself (`@ingroup all_tests`), so its title shows in the Doxygen nav; the
generator only adds modules and suites below it, and fails if a source-defined area group is
not in `all_tests` or a source-defined suite group is not in its module. Members of an area
group are upstream's helpers inside its `@{ … @}` spans, never test cases (each `ZTEST` lands
in its suite group). The zephyr branch carries no group blocks of ours.

A module's suites are the ones it has tests of (a suite it only declares gets no group
there). Every generated suite group has the id `<module group>__<suite>`, not the bare suite
name. There are two causes:

- A suite can have the name of a C function (`irq_offload`, `printk`). With a bare id,
  Doxygen resolves `@see irq_offload()` to the group, and zdocs shows a dead link.
- Two modules can have tests of the same suite (today `workqueue_api`, in
  `workq/user_work` and `workq/work_queue`). With a bare id, this suite is one group in
  both modules.

`testspec_scope.py generate` writes these groups to `testspec-gen/suites.json`. The testspec
input filter (`doxygen_filter_kconfig.py --suites`) changes the suite argument of each ZTEST
to the qualified group, line for line. The `testmodule_suite_qualifier = "__"` of the test
specification (conf.py) gives the test cases the real suite name again. A suite group that
the sources define by hand keeps its name (today there is none), and the generator fails if
such a group is for a suite that two modules have tests of. The fallback id of a test case
without `@testid` contains the group name: `testspec-<module group>__<suite>-<function>`.
`testspec_check.py` fails on a (suite, function) pair that two modules have (CROSS-MODULE):
a result of it would be ambiguous.

A module is out of scope when its area lists `modules:` without it: today
`tests/subsys/logging/dictionary` (a pytest harness, no ZTEST) and
`tests/subsys/logging/log_syst` (needs the MIPI SyS-T module, which the workspace does not
carry; its tests keep their ids). Run twister over the scope's modules, not its area paths.
Test ids are added to the sources by `doc/_scripts/assign_testids.py` (by hand; ledger
`doc/testids.yaml`). It gives an id to the doc comment Doxygen attaches to a ZTEST, across
blank lines, conditional directives and plain comments, not across a `#define`
(`doxygen_filter_kconfig.attached_doc()`). Adding a test area means an entry in `doc/test-scope.yaml`, then running
that script. It lists the ZTESTs it cannot give an id: undocumented ones, skip stubs, and undocumented
twins (the feature-off copy of a documented test in the other branch of a conditional, which
the test specification leaves out).

## `queue.h_` — Why the Unusual Name

This file is a branch-local workaround: it extracts the queue portion of the upstream
`kernel.h` monolith into a standalone file so that the doxygen `INPUT` can be kept narrow and
rebasing against upstream Zephyr is less painful. It is not an upstream Zephyr convention.

## Key Source Files

### Implementation (in `../zephyr/`)
- `kernel/queue.c` — `k_queue_*` implementation; `sys_sflist_t` + `k_spinlock`
- `include/zephyr/kernel/queue.h_` — public API header; `@defgroup queue_apis`

### Tests (in `../zephyr/tests/kernel/queue/`)
- `src/main.c` — `ZTEST_SUITE` + `@defgroup` anchors
- `src/test_queue_contexts.c` — context/threading tests; has existing `ZEP-SRS-20-*` refs
- `src/test_queue_fail.c` — error/failure tests
- `src/test_queue_loop.c` — stress/loop tests
- `src/test_queue_user.c` — userspace API tests

### Documentation config (in `doc/`)
- `documents.yaml` — the document registry (read by zdocs)
- `needs_config.toml` — shared sphinx-needs types, links and fields
- `_doxygen/safety-api-groups.dox` — API group stubs
- `dox/*/Doxyfile.in`, `dox/*/mainpage.md` — Doxygen templates and introductions
- The Sphinx documents sit in three folders: `specification/` (requirements, architecture,
  api-documentation, test-specification), `verification/` (test-report) and `governance/`
  (safety-committee). Each registry entry names its folder with `doc_dir`. The folder is not
  the navigation group: api-documentation is in `specification/` and in the `reference` group.
  `governance/` also holds independent-safety-assessment.
- `specification/api-documentation/queue_apis.rst` — Breathe pull for API doc
- `specification/api-documentation/satisfied-requirements.rst` — `impl` needs (`symbolneeds::`)
- `specification/test-specification/`, `verification/test-report/` — the sphinx-needs test spec and report
- `specification/requirements/` — requirements document (generated `req` needs; see Requirements generation)
- `governance/safety-committee/` — governance, rendered by `strictdoc_runner`. It needs the
  `safety-committee` west group. Without its sources, `doc/CMakeLists.txt` builds from a copy of the
  registry without it (`SAFETY_DOC_COMMITTEE`, `_scripts/registry_without.py`), and the smoke pages
  link to it only under the Sphinx tag `committee`.
- `governance/independent-safety-assessment/` — the ISA findings, rendered by `strictdoc_runner`
  from `../doc/isa_zephyr/docs` (same west group, pinned to a local commit with the StrictDoc 0.27
  grammar). Its relations go to committee items: StrictDoc reads the committee tree too
  (`strictdoc_link_dirs`) and the `:ref:` links resolve into the committee document by
  intersphinx. Built only with the committee document (`SAFETY_DOC_ISA`); Sphinx tag `isa`.
- `_extensions/strictdoc_runner.py` — runs `strictdoc export` on Sphinx build-init (safety-committee, independent-safety-assessment)
- `_extensions/skip_classes.py` — `skipclasscounts::`, the test report's skips by class and board
- `_scripts/` — Doxygen input filters (`FILTER_PATTERNS`)

### Requirements (in `../doc/reqmgmt/docs/software_requirements/`)
- `queues.sdoc` — `ZEP-SRS-20-*`
- `lifos.sdoc` — `ZEP-SRS-23-*`
- `fifos.sdoc` — `ZEP-SRS-24-*`

## Open Work Items

Tracked in `../claude/traceability-reconciliation/next-session.md` (phase plan, decisions,
work items) and `../claude/traceability-reconciliation/issues/` (deferred issues).
