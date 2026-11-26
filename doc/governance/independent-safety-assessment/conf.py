# Independent Safety Assessment — zdocs conf.py shim.
import os
import sys
from pathlib import Path

sys.path.insert(0, os.environ["ZDOCS_CONF_DIR"])

from zdocs_conf import configure

# strictdoc_runner is a downstream extension: add its directory AFTER
# zdocs_conf has put the engine's _extensions first (see the Safety Committee
# conf.py).
sys.path.append(os.environ["SAFETY_EXTENSIONS_DIR"])

configure(
    globals(),
    doc_dir=Path(__file__).resolve().parent,
    project="Zephyr Independent Safety Assessment",
    author="Zephyr Project Contributors",
    copyright_holder="Zephyr Project Contributors",
    extensions=[
        "strictdoc_runner",
        # The assessment has an SVG diagram, which xelatex cannot embed: the
        # PDF gets a PDF copy of it (rsvg-convert).
        "sphinxcontrib.rsvgconverter",
    ],
)

# The assessment's StrictDoc sources live in the isa_zephyr west project.
# Its parent and child relations go to the Safety Committee items
# (FSM_PLAN_*, SM_*, ...), so StrictDoc reads the committee sources too
# (strictdoc_link_dirs) with the committee's project config (the
# @plan_grammar alias). The runner keeps only the assessment's RST; its
# :ref: links to committee items resolve into the Safety Committee document
# through intersphinx. doc/CMakeLists.txt builds this document only together
# with that one.
_topdir = Path(os.environ["ZDOCS_WEST_TOPDIR"])
_committee_dir = _topdir / "doc" / "safety-committee" / "FSM_and_Concept"
strictdoc_source_dir = str(_topdir / "doc" / "isa_zephyr" / "docs")
strictdoc_link_dirs = [str(_committee_dir)]
strictdoc_config = str(_committee_dir / "strictdoc_config.py")
