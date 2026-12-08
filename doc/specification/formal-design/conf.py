# Zephyr Kernel Formal Design Specification — zdocs conf.py shim.
#
# ZDOCS_CONF_DIR is exported into every sphinx-build by zdocs' sphinx.cmake and
# equals <engine>/sphinx. Deriving the engine root from it rather than from
# __file__ arithmetic is deliberate: external_content builds from a COPY of this
# directory, so relative paths out of the source tree do not survive.
import os
import sys
from pathlib import Path

sys.path.insert(0, os.environ["ZDOCS_CONF_DIR"])

from zdocs_conf import configure, need_layout

# tla_domain is a downstream extension (see _extensions/README.rst): appended
# after zdocs_conf, never before, so it cannot shadow an engine module.
sys.path.append(os.environ["SAFETY_EXTENSIONS_DIR"])

configure(
    globals(),
    doc_dir=Path(__file__).resolve().parent,
    project="Zephyr Kernel Formal Design Specification",
    author="Zephyr Project Contributors",
    copyright_holder="Zephyr Project Contributors",
    extensions=[
        "tla_domain",
        # The role :kconfig:option: (no Kconfig database here): it resolves
        # through intersphinx against the Kconfig Reference.
        "zephyr.kconfig",
    ],
)

# The Safety Committee document is left out of a build without its sources
# (SAFETY_DOC_COMMITTEE in doc/CMakeLists.txt). The tag lets xref-test.rst
# link to it only when the registry has it.
if "committee" in intersphinx_mapping:
    tags.add("committee")

# The TLA+ spec library and the object modules (the pages of the folders, see
# below). The source_file field of a model property is relative to the safety
# repository, the repository of the spec.
tla_spec_dir = Path(os.environ["SAFETY_TLA_SPEC_DIR"])
tla_spec_paths = [str(tla_spec_dir / "lib"), str(tla_spec_dir / "arch" / "arm"), str(tla_spec_dir / "kernel")]
tla_source_root = str(tla_spec_dir.parents[1])

# Links. @c-api-function: the Safety API (Doxygen). @kconfig and CONFIG_X in the
# doc comments: the Kconfig Reference (intersphinx). A requirement UID in a doc
# comment: its need. @c-function stays a literal: the modelled functions are
# the implementations (z_impl_*) and the static functions of the kernel, which
# no document of the docset has.
tla_c_api_function_role = "dox_api"
tla_kconfig_role = "kconfig:option"
tla_prose_links = [
    (r"\bCONFIG_[A-Z0-9_]+\b", "kconfig:option"),
    (r"\bZEP-S(?:Y)?RS-\d+(?:-\d+)?(?![\w-])", "need"),
]

# The page of each folder of the library is its README.rst, in the tree of
# the spec (as Zephyr collects the documentation of its boards and samples).
# external_content copies spec/tla/README.rst, each README.rst of the
# folders of the model and the pages of the modules (<folder>/doc/<Module>.rst)
# to the same path in the source tree of the document. formal-model.rst lists
# spec/tla/README.rst, and each page lists the pages of its folders and
# modules. The pages of verification/ are in the Formal Verification
# Report.
external_content_contents += [(tla_spec_dir, "README.rst")] + [
    (tla_spec_dir, f"{folder}/**/*.rst") for folder in ("kernel", "arch", "lib")
]

# The pages of the modules are four levels below the start page, and their
# sections (also the sections of the .tla files) below that: the sidebar
# shows all levels of the current page (zdocs default: 3).
html_theme_options = {**html_theme_options, "navigation_depth": -1}
# The table of contents (sidebar, "On this page") lists the sections, not
# each TLA+ definition: a module has up to 90 of them.
toc_object_entries = False

# The zdocs card for the model properties: the needtable of properties.rst
# shows their fields, so the card shows only the text and the links.
needs_layouts = {"zdocs_prop": need_layout(fields=[])}
needs_default_layout = "zdocs_prop"
