# Copyright (c) 2026 inovex GmbH
#
# SPDX-License-Identifier: Apache-2.0

"""The real spec library (spec/tla/**/*.tla): each module parses, its tags
are known, and its Unicode view keeps the layout of the ASCII text."""

import re
from pathlib import Path

import pytest
from pygments.token import Comment, Operator
from test_tla_unicode import _alignment_pairs, _sig

from tla_domain import EXPECTED, GRAINS, KINDS, TAGS, _section_title
from tla_extract import parse_file
from tla_unicode import ascii_tokens, unicode_tokens

SPEC = Path(__file__).resolve().parents[3] / "spec" / "tla"
FILES = sorted(SPEC.rglob("*.tla")) if SPEC.is_dir() else []
SPECS = pytest.mark.parametrize("path", FILES, ids=lambda p: str(p.relative_to(SPEC)))

#: A source is a requirement UID or a document.
SOURCE = re.compile(r"^(ZEP-SRS-\d+-\d+|ZEP-SYRS-\d+|doc:\S+)$")
#: The bullets of a junction list, ASCII -> Unicode.
BULLETS = {"/\\": "∧", "\\/": "∨"}


#: The sections of a module of the library (kernel/, arch/), in this order. A
#: module has the ones that it needs. The title of a section is the first
#: sentence of the comment after a ---- line.
SECTIONS = [
    "Constants and variables",
    "Helpers",
    "Queries",
    "Template operators",
    "Initial state",
    "Sub-actions",
    "Contract operators",
    "Step actions",
    "Environment actions",
    "Next-state relation",
    "Behavior properties",
    "Requirement properties",
]
LIBRARY = [p for p in FILES if p.relative_to(SPEC).parts[0] in ("kernel", "arch")]


def _units(path):
    module = parse_file(path)
    return [u for u in module.units if u.kind in ("definition", "constants", "variables")]


def test_the_spec_library_is_there():
    assert FILES, f"no .tla files in {SPEC}"


@SPECS
def test_the_module_parses_without_problems(path):
    assert parse_file(path).problems == []


@SPECS
def test_the_tags_are_known(path):
    module = parse_file(path)
    bad = []
    for unit in module.units:
        for tag, value, line in unit.tag_lines:
            word = value.partition(" ")[0]
            if (
                tag not in TAGS
                or (tag == "kind" and value not in KINDS)
                or (tag == "expected" and word not in EXPECTED)
                or (tag == "grain" and value not in GRAINS)
                or (tag == "source" and not SOURCE.match(value))
            ):
                bad.append((line, tag, value))
    assert bad == []


@SPECS
def test_each_aligned_line_stays_below_the_same_token(path):
    """In ASCII, a line starts below a token of a line above. In Unicode, the
    line starts below the same token."""
    bad = []
    for unit in _units(path):
        ascii_lines = ascii_tokens(unit.text)
        uni_lines = unicode_tokens(unit.text)
        for k, p, idx in _alignment_pairs(ascii_lines):
            if _sig(uni_lines[k])[0][0] != _sig(uni_lines[p])[idx][0]:
                bad.append((unit.name, unit.start_line + k))
    assert bad == []


def _side(col, bullet):
    return (col > bullet) - (col < bullet)


@SPECS
def test_each_line_keeps_its_side_of_the_bullets_above(path):
    """A line that starts right of, below or left of a bullet of a line above
    keeps that relation in Unicode (right of it: the line continues the item)."""
    bad = []
    for unit in _units(path):
        ascii_lines = ascii_tokens(unit.text)
        uni_lines = unicode_tokens(unit.text)
        for k in range(len(ascii_lines)):
            a_sig, u_sig = _sig(ascii_lines[k]), _sig(uni_lines[k])
            if not a_sig or a_sig[0][1] in Comment:
                continue
            for i in range(k):
                a_bullets = [
                    c for c, t, v in _sig(ascii_lines[i]) if t in Operator and v in BULLETS
                ]
                u_bullets = [
                    c for c, t, v in _sig(uni_lines[i]) if t in Operator and v in BULLETS.values()
                ]
                for a_col, u_col in zip(a_bullets, u_bullets):
                    if _side(a_sig[0][0], a_col) != _side(u_sig[0][0], u_col):
                        bad.append((unit.name, unit.start_line + k))
    assert bad == []


@pytest.mark.parametrize("path", LIBRARY, ids=lambda p: str(p.relative_to(SPEC)))
def test_the_sections_of_a_library_module(path):
    module = parse_file(path)
    units = [u for u in module.units if u.kind == "comment" and u.section]
    titles = [_section_title(u.doc.strip(), u.doc_lines)[0] for u in units]
    assert titles, "no sections"
    assert [t for t in titles if t not in SECTIONS] == []
    assert titles == sorted(titles, key=SECTIONS.index)
