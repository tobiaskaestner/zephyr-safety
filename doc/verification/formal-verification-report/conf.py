# Formal Verification Report — zdocs conf.py shim.
#
# ZDOCS_CONF_DIR is exported into every sphinx-build by zdocs' sphinx.cmake and
# equals <engine>/sphinx. Deriving the engine root from it rather than from
# __file__ arithmetic is deliberate: external_content builds from a COPY of this
# directory, so relative paths out of the source tree do not survive.
import os
import sys
from pathlib import Path

sys.path.insert(0, os.environ["ZDOCS_CONF_DIR"])

from zdocs_conf import configure

# tla_domain and tlc_runs are downstream extensions (see
# _extensions/README.rst): appended after zdocs_conf, never before, so they
# cannot shadow an engine module. The domain renders the models of
# spec/tla/verification/mc (tla:module-body), and its roles link into the
# formal design through intersphinx (:external+formal:tla:def:`KSem!Give`).
# tlc_runs renders the runs of a file mc.yaml (tlc-runs).
sys.path.append(os.environ["SAFETY_EXTENSIONS_DIR"])

configure(
    globals(),
    doc_dir=Path(__file__).resolve().parent,
    project="Formal Verification Report",
    author="Zephyr Project Contributors",
    copyright_holder="Zephyr Project Contributors",
    extensions=[
        "tla_domain",
        "tlc_runs",
        # The role :kconfig:option: (no Kconfig database here): it resolves
        # through intersphinx against the Kconfig Reference.
        "zephyr.kconfig",
        # The dropdowns of the traces (tlc-results).
        "sphinx_design",
    ],
)

# The Safety Committee document is left out of a build without its sources
# (SAFETY_DOC_COMMITTEE in doc/CMakeLists.txt). The tag lets xref-test.rst
# link to it only when the registry has it.
if "committee" in intersphinx_mapping:
    tags.add("committee")

# The pages of the checks are the files README.rst of spec/tla/verification,
# in the tree of the spec (as the formal design collects the pages of the
# modules). external_content copies each of them to the same path in the
# source tree of the document: verification/README.rst lists the others.
tla_spec_dir = Path(os.environ["SAFETY_TLA_SPEC_DIR"])
external_content_contents += [(tla_spec_dir, "verification/**/README.rst")]

# The models: each folder of spec/tla/verification/mc with a model. The runs:
# the files mc.yaml of these folders, read with scripts/tla/mc_runs.py.
tlc_runs_suite = str(tla_spec_dir / "verification" / "mc")
tlc_runs_scripts = str(tla_spec_dir.parents[1] / "scripts" / "tla")
tla_spec_paths = sorted({str(p.parent) for p in Path(tlc_runs_suite).rglob("MC*.tla")})
# The results: the output folder of a TLC run (SAFETY_TLC_OUT in
# doc/CMakeLists.txt), or none.
tlc_results_dir = os.environ.get("SAFETY_TLC_OUT")
# The title of a step of a trace: the fields of the observation variable obs
# of the object modules (KSem: the call of the step), if the step changes it.
tlc_trace_step = {"obs": ["op", "actor", "obj", "args", "timeout", "ret", "woken"]}
tla_source_root = str(tla_spec_dir.parents[1])

# Links in the doc comments of the models and in the comments of the
# configurations, as in the formal design (its conf.py has the reasons).
tla_c_api_function_role = "dox_api"
tla_kconfig_role = "kconfig:option"
tla_prose_links = [
    (r"\bCONFIG_[A-Z0-9_]+\b", "kconfig:option"),
    (r"\bZEP-S(?:Y)?RS-\d+(?:-\d+)?(?![\w-])", "need"),
]
