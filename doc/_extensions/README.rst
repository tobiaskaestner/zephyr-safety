Sphinx Extensions
=================

This directory holds the **downstream** Sphinx extensions of the safety docset —
the ones specific to this project rather than to the documentation engine.

The generic machinery (``doxygen_parser``, ``twister_reader``, ``rst_builders``,
``test_module`` with its ``testmodule`` / ``testreport`` / ``twisterinfo``
directives, and ``xref_builder``) lives in the zdocs engine at
``tools/zdocs/sphinx/_extensions/``, together with its test suite.


Modules
-------

``strictdoc_runner.py``
    Runs ``strictdoc export`` on Sphinx build-init to generate the requirements
    RST from the StrictDoc sources. Used by ``requirements`` and
    ``safety-committee``.

``external_content.py``
    A copy of Zephyr's ``zephyr.external_content`` (Apache-2.0, no
    changes). It copies sources from outside the document folder into the
    Sphinx source tree. The benchmark guide loads it only when zdocs did not
    load the Zephyr module, so its app and board pages (beside their code
    in ``tests/benchmarks/``) are also there without ``ZEPHYR_BASE``.

``timeline_viz/``
    The ``timeline-viz`` directive: a timing diagram from a TDL file, as
    inline SVG. It uses the compiler and the renderer of
    ``scripts/timeline-viz`` (see its ``README.md``) and needs Node on
    ``PATH``. Used by ``benchmark-guide``.

``skip_classes.py``
    The ``skipclasscounts`` directive: the test report's skipped results by
    zdocs ``skip_class`` and board (one ``:need_count:`` per cell, the boards
    from the run's ``twister.json``). Used by ``test-report`` (``skips.rst``).

``tla_domain.py`` (with ``tla_lexer.py``, ``tla_unicode.py``, ``tla_extract.py``, ``tla_static/``)
    The ``tla`` domain: it shows the TLA+ specs (``spec/tla/*.tla``) in a
    document. The ASCII ``.tla`` files stay the source for TLC and Apalache.
    Used by ``formal-design`` (``formal-model.rst`` and the page
    ``README.rst`` of each folder of ``spec/tla``) and by
    ``formal-verification-report`` (the models of ``spec/tla/verification/mc``).
    The tests are in ``_tests/``.

    - ``tla_lexer.py``: a Pygments lexer for TLA+ (ASCII and Unicode), names
      ``tla`` and ``tlaplus``. ``tla-unicode`` shows ASCII as Unicode.
    - ``tla_unicode.py``: the ASCII-to-Unicode rendering (the tlauc table),
      token-aware. It does not change comments or strings.
    - ``tla_extract.py``: it splits a module into its units (definitions,
      declarations, comments) and reads the doc comment of each unit.
    - ``tla_domain.py``: the directives ``tla:module``, ``tla:definition``,
      ``tla:module-body`` and ``tla:property``, the roles ``:tla:mod:`` and
      ``:tla:def:``.

``tlc_runs.py``
    The ``tlc-runs`` directive: the TLC runs of a folder of
    ``spec/tla/verification/mc``, from its file ``mc.yaml``; the
    ``tlc-results`` directive: their results, from the output of a TLC run.
    Used by ``formal-verification-report`` (the page ``README.rst`` of each
    folder of the models). It needs ``tla_domain``, and ``sphinx_design``
    for the traces. See "The TLC runs" below.


The TLA+ domain
---------------

Directives:

.. code-block:: rst

    .. tla:module:: KSem
       :body:              (all definitions after the header)
       :property-needs:    (with :body:, see below)
       :no-declarations:   (the header shows EXTENDS, not CONSTANTS and VARIABLES)

    .. tla:definition:: Give          (the module of the tla:module above)
    .. tla:definition:: KSem!Give
       :ascii:

    .. tla:module-body:: KSem
       :exclude: Init, Spec
       :header: Overview   (a first section with the header of the module)

    .. tla:property:: NoWaitWhileAvailable
       :expresses: ZEP-SRS-5-3, ZEP-SRS-5-4
       :kind: invariant
       :expected: hold

``:tla:def:`KSem!Give``` links to a definition, ``:tla:mod:`KSem``` to a
module. A module argument is a name or a path. The extension finds a name as
``<name>.tla`` in the directories of ``tla_spec_paths`` (relative to
conf.py). ``tla:module-body`` does not show a definition that the page
showed before it, nor the declarations that a ``tla:module`` header on the
page showed.

**Sections.** A comment right after a ``----`` line opens a section of the
module: ``tla:module-body`` makes it a section of the page, with the first
sentence of the comment as the title and the rest as text. With ``:header:
<title>``, the first section has that title and what the module builds on:
its doc comment, ``EXTENDS``, its ``INSTANCE`` definitions and its ``ASSUME``
statements. The ``CONSTANTS`` and ``VARIABLES`` are in the section of the
module that has them. The page of a module in the formal
design document (``spec/tla/<folder>/doc/<Module>.rst``) uses it below its
section "Module Specification".

**Extent of a definition.** Only the text between the module header and
the footer is read. A unit starts at a line with code at column 0. It ends
before the next line at column 0: the next unit, a comment at column 0, a
``----`` line, a nested module or the footer. Lines with indentation belong
to the unit above them. The head is the text before the first ``==``
outside brackets: ``Name``, ``Name(p)``, ``Name[x \in S]``, infix ``a OP b``,
prefix ``OP a``, postfix ``a OP``, with ``LOCAL`` or ``INSTANCE``. A
``RECURSIVE`` line belongs to the next definition of its name. Thus a
comment at column 0 inside a definition body cuts the definition: the
indented lines after it belong to no unit and give a warning. Indent the
comments in a body. A header or a footer inside a block comment is text.

**Limits of the parser.** A body that continues at column 0 (``Init ==``,
then ``/\ x = 0`` at column 0) is split into units. A nested comment in a
doc comment leaves ``*)`` in the prose. The lexer reads PlusCal inside a
comment as code, so the Unicode view converts it. The rule ``relative``
re-indents the continuation lines of a block comment. An ``EXTENDS`` list
that continues on a second line links its names as definitions.

**Doc comment.** The comment lines at column 0 directly above a unit (no
blank line between) are its doc comment: ``\*`` lines or a ``(* *)``
block (also a box). The extension removes the comment markers, dedents the
text and parses it as reStructuredText (``tla_prose = "text"`` shows plain
paragraphs). A comment with a blank line below it is a section comment. One
line gives a rubric. In reStructuredText, ``\`` is an escape character.
Thus write TLA+ operators in the prose as literals, for example ``/\``. The
tags are the end of the doc comment: from the first line of the last paragraph
that starts with ``@``, each line is a tag or continues the value of the tag
above it. A line that starts with ``@`` in an earlier paragraph is prose:

============================  =============================================  =====================
Tag                           Meaning                                        Need field
============================  =============================================  =====================
``@expresses <UID>``          the requirement that the property expresses    link ``expresses``
                              (one UID for each line, repeatable)
``@source <source>``          the source of a property of the property       ``tla_source``
                              part: a requirement UID, or ``doc:<page>``     (joined, ``;``),
                              for a document (repeatable). A UID is also     ``tla_documents``
                              an ``expresses`` link.                         (the documents) and
                                                                             link ``expresses``
``@kconfig <CONFIG_X>``       the Kconfig option of a constant, or the       ``tla_kconfig``
                              option under which a property applies          (joined, ``;``)
                              (repeatable, more than one symbol on a line
                              with spaces or commas). Shown as a field.
``@assumption <text>``        an item of an assumption module: the code      (none)
                              location or the document that it rests on
                              (repeatable). Shown as plain text.
``@kind <kind>``              ``invariant``, ``action-property``,            ``kind``
                              ``liveness``, ``probe``, ``action`` or
                              ``definition`` (default)
``@c-function <name>``        the C function that an action models           ``c_function``
                              (repeatable)                                   (joined, ``;``)
``@c-api-function <name>``    the API function that a user calls for the     (none)
                              action, when the modelled function is its
                              implementation (``z_impl_k_sem_give`` for
                              ``k_sem_give``). Shown as a field
                              (repeatable)
``@expected violation``       TLC must report a counterexample. A remark     ``expected``
                              in parentheses can follow (the configurations  (``hold`` / ``violation``)
                              and the finding); it is shown after the value
``@grain fine``               the step of the action is finer than the       (none)
                              grain of its module (``coarse`` or ``fine``,
                              see ``design/grain.rst`` of the
                              formal design document)
``@type: <type>;``            the type annotation of Apalache (also          (none)
                              ``@typeAlias``). Not shown.
============================  =============================================  =====================

**Links.** The configuration gives a role for the names of the tags
``@c-function`` (``tla_c_function_role``), ``@c-api-function``
(``tla_c_api_function_role``) and ``@kconfig`` (``tla_kconfig_role``), and
the patterns that become references in the text of a doc comment
(``tla_prose_links``, for example ``CONFIG_X`` and the requirement UIDs).
The text in a ``.tla`` file stays plain: the extension adds the roles. A
name in an inline literal gets no link.

The extension also sets ``tla_module``, ``source_file`` (relative to
``tla_source_root``) and ``source_line`` (the line of the head). An option
of ``tla:property`` replaces the tag value. Without a ``@kind`` and without
``:kind:``, the extension uses the formula: ``~>``, ``<>``, ``WF_`` or
``SF_`` give ``liveness``, ``[][`` gives ``action-property``, else ``invariant``. An
unknown tag or value gives a warning.

**Property needs.** ``tla:property`` makes one need of the type ``prop``
with the id ``PROP-<Module>-<Name>`` (``tla_property_id``). Its title is
the name, its content is the doc comment and the formula. With
``:property-needs:``, the body makes a need of each definition that has an
``@expresses`` tag, a ``@source`` tag or the kind ``invariant``, ``action-property``,
``liveness`` or ``probe``. The kind ``action`` (a step of the system, for
example a model of a C function) does not make a need. The kind
``action-property`` is a rule for each step (``[][A]_v``), the term of the
TLC output ("Action property ... is violated").

**Unicode alignment.** Each Unicode symbol takes one column. The
indentation of each line is calculated again: a line with the same
indentation as the nearest line above it gets the new indentation of that
line, so the bullets of a list stay in one column. A line with more
indentation starts below the same character of that line as in ASCII (below
``IF``, below ``LET``). If the line starts to the right of the end of that
line, it keeps its distance to the indentation. Trailing comments that were
in one column stay in one column. ``tla_unicode_align = "pad"`` keeps each
ASCII column instead (spaces after each symbol). ``tla_unicode = False``
shows ASCII. The browser font must have the symbols (see
``tla_static/tla_domain.css``).

**Vocabulary.** ``doc/needs_config.toml`` declares the need type ``prop``,
the link ``expresses`` and the fields ``kind``, ``expected``,
``tla_module`` and ``c_function``. A model property also uses the fields
``source_file`` and ``source_line`` of the design elements. The test
project (``_tests/roots/test-tla``) declares the same vocabulary in its
``conf.py``.

**Wiring.** ``doc/CMakeLists.txt`` gives the Sphinx builds the directory of
the spec library as ``SAFETY_TLA_SPEC_DIR``. The ``conf.py`` of the
formal design document sets ``tla_spec_paths`` (``spec/tla/lib``, ``arch/arm``, ``kernel``) and
``tla_source_root`` (the safety repository) from it.

**Rebuilds.** Sphinx does not read a page again when the code of the
extension changes. Delete the doctrees of the document to see a change of
the extension.

**Tests.** Run them with the Python environment of the workspace::

    ../.venv/bin/python -m pytest doc/_extensions/_tests --basetemp=<scratch dir>

The Sphinx test project must build with ``-W``::

    PYTHONPATH=doc/_extensions ../.venv/bin/sphinx-build -W -b html doc/_extensions/_tests/roots/test-tla <out dir>

The TLC runs
------------

::

   .. tlc-runs:: kernel/sem
      :module: MCKSem

The argument is a folder of ``tlc_runs_suite`` (the folder
``spec/tla/verification/mc``); ``:module:`` keeps the runs of one model. The
directive reads the file ``mc.yaml`` of the folder with
``scripts/tla/mc_runs.py`` (``tlc_runs_scripts``), so a page and the runner
``run_tlc.sh`` read the runs with the same schema and the same checks. An
error of the file is a warning, and the directive shows nothing.

It shows two tables:

- The runs: one row per run, in the order of the file. The configuration,
  the first comment of its file ``.cfg`` (plain text: the characters of RST
  markup are escaped, so a wildcard ``p7_*`` stays as it is; then the links
  of ``tla_prose_links``), and the expected result with the states, the depth
  and the tags. An expected violation reads by its reason: "the fault
  detected" (``expect: detected``, a mutant), "outside the assumption of
  use" (``expect: outside-aou``), or plain (``expect: fail``, a design
  finding that is still recorded as expected).
- The checks: one row per invariant or property of the configuration files
  (``INVARIANT(S)``, ``PROPERTY(IES)``), one column per run. "✗": the run
  expects TLC to report a violation of it (the property of ``violates``,
  each probe of a run with ``expect: probes``); "✓": the run checks it. A
  run that expects a violation stops at it, so a "✓" of such a run does not
  say that the property holds.

The sensitivity runs (tag ``sensitivity``) have a table of their own below,
with their base run; their comment ends before the copy of the comment of
the base ("The comment of the base:"). The matrix leaves a sensitivity run
out unless it checks other names than its base. A matrix with more runs
than ``tlc_matrix_columns`` (default 12) is split into blocks of equal
width, each with the names that its runs check. The results of the
sensitivity runs are a table of their own too.

``violates`` names the property as TLC reports it: the definition behind an
alias (``K!X`` for ``Prop_X == K!X``). The matrix marks the alias. Each name
links (``:tla:def:``) to the model of the folder that defines it (a probe
module ``EXTENDS`` the model, so its runs check names of the model), so the
page renders each model of the folder with ``tla:module-body``.

::

   .. tlc-results:: kernel/sem

The results of the same runs, from the output folder of a TLC run
(``tlc_results_dir``; the formal verification report sets it from
``SAFETY_TLC_OUT``, a CMake option of ``doc/``): ``results.tsv`` and the log
of each run, as ``run_tlc.sh`` writes them. One row per run with the
verdict (an unexpected one in bold), the result, the states, the depth, the
time and links to its traces; a run that is not in ``results.tsv`` is "not
run" (the selection of the run left it out). Below the table, a dropdown for
each trace of the logs: the trace of a violation, and for a run with probes
the trace that reaches each probe. The first state shows all variables, each
later state the variables that change; a lasso ends with the state that the
behavior goes back to, or with stuttering. Without ``tlc_results_dir`` the
directive says that the build has no results. ``results.tsv`` decides which
runs have results: an old log of a run that is not in it is not read.

With ``:summary:`` the directive shows only the run (its date, the TLC
version, the output folder) and the counts of the verdicts of the runs of
the folder; a page puts it at the top of its results and then one table for
each model (``:module:``). A run must have its table once on a page: the
links of its traces are labels of the page.

The title of a step of a trace is the label of TLC (the action and its place
in the module), unless the step changes a variable of ``tlc_trace_step``
(``{variable: [field, ...]}``): then it is these fields of the record value
of the variable, without an empty value (``<<>>``, ``{}``, ``""``,
``"none"``) and a string without its quotes. The report uses the variable
``obs`` of the object modules, which records the call of each step
(``op: take, actor: t1, obj: s1, timeout: FOREVER, ret: 1``).

The tests are ``_tests/test_tlc_runs.py``, on the test project
``roots/test-tlc-runs`` (``tlc-out/`` is a small output of a TLC run).

Adding this directory to ``sys.path``
-------------------------------------

``zdocs_conf`` puts the engine's ``_extensions`` at ``sys.path[0]``. A
``conf.py`` shim that needs a module from here must **append** this directory,
never prepend it — prepending would let a same-named module here shadow the
engine's copy:

.. code-block:: python

    # doc/ is where the registry lives, however deep the document sits.
    sys.path.append(str(Path(os.environ["ZDOCS_REGISTRY"]).parent / "_extensions"))
