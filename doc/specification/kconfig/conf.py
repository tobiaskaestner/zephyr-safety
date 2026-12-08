# Kconfig Reference — zdocs conf.py shim.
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

configure(
    globals(),
    doc_dir=Path(__file__).resolve().parent,
    project="Kconfig Reference",
    author="Zephyr Project Contributors",
    copyright_holder="Zephyr Project Contributors",
    extensions=[
        "zephyr.kconfig",
    ],
)

# The Kconfig database of Zephyr and of the modules of the workspace, as the
# bridle project builds its Kconfig document: zephyr.kconfig parses the Kconfig
# tree and the search page (index.rst) shows each option. The other documents
# load zephyr.kconfig without the database and resolve :kconfig:option: through
# intersphinx against this document.
kconfig_generate_db = True
# A module with "kconfig-ext" has its Kconfig file in <path>/modules/<name>/.
kconfig_ext_paths = [os.environ["ZEPHYR_BASE"]]
