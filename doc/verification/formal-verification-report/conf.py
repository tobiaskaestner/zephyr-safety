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

# tla_domain is a downstream extension (see _extensions/README.rst): appended
# after zdocs_conf, never before, so it cannot shadow an engine module. This
# document has no TLA+ directives: it loads the domain for its roles, which
# link into the formal design through intersphinx
# (:external+formal:tla:def:`KSem!Give`).
sys.path.append(os.environ["SAFETY_EXTENSIONS_DIR"])

configure(
    globals(),
    doc_dir=Path(__file__).resolve().parent,
    project="Formal Verification Report",
    author="Zephyr Project Contributors",
    copyright_holder="Zephyr Project Contributors",
    extensions=[
        "tla_domain",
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
