# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The list file of the kind twister: one line is one point, one test scenario on one platform.

    <root> <path> <scenario> <platform> [allow=<status>,<status>]

root        safety: the path is below the safety repo (the unit tests, tests/kernel/unit/...). The run gives
                twister -x=ZEPHYR_MODULES=<safety repo>.
            zephyr: the path is below the zephyr folder of the selected tree (tests/kernel/semaphore/...).
path        the test folder (where testcase.yaml or tests.yaml is), relative to the root.
scenario    the scenario id of the test (the key below "tests:" in its testcase.yaml).
platform    the twister platform (unit_testing, native_sim, ...), no board qualifier.
allow=      optional. The statuses of a test case that do not fail the check: skipped, filtered (or both,
            with a comma). Without it, a test case that is not passed is a failed check.

The id of a point is <scenario>@<platform>. Blank lines and lines that start with "#" are comments. The
rules of this parser:

- A line has 4 fields, or 5 with a key. Each field has an allowed form.
- The point ids are unique.
- The text must end with a newline.
"""

import re
from dataclasses import dataclass
from pathlib import Path

ROOTS = ("safety", "zephyr")
ALLOWED = ("skipped", "filtered")
SCENARIO = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.\-]*$")
PLATFORM = re.compile(r"^[a-z0-9][a-z0-9_\-]*$")
PATH = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.\-]*(/[A-Za-z0-9_][A-Za-z0-9_.\-]*)*$")


class ListError(ValueError):
    """A list file with an error. The text starts with the file and the line number."""


@dataclass(frozen=True)
class Test:
    root: str
    path: str
    scenario: str
    platform: str
    allow: tuple = ()           # the statuses that do not fail the check, sorted
    lineno: int = 0

    @property
    def id(self):
        return f"{self.scenario}@{self.platform}"

    @property
    def axes(self):
        return {"root": self.root, "path": self.path, "scenario": self.scenario, "platform": self.platform}


def _lines(text, where):
    if text and not text.endswith("\n"):
        raise ListError(f"{where}: the last line has no newline")
    for n, raw in enumerate(text.split("\n")[:-1] if text else [], 1):
        words = raw.split()
        if words and not words[0].startswith("#"):
            yield n, words


def parse_tests(text, where="tests.txt"):
    out, seen = [], {}
    for n, w in _lines(text, where):
        if len(w) not in (4, 5):
            raise ListError(f"{where}:{n}: {len(w)} fields, a line has <root> <path> <scenario> <platform> [allow=...]")
        root, path, scenario, platform = w[:4]
        if root not in ROOTS:
            raise ListError(f"{where}:{n}: root {root!r} is not one of {', '.join(ROOTS)}")
        if not PATH.match(path) or ".." in path.split("/"):
            raise ListError(f"{where}:{n}: path {path!r} is not a relative path of names")
        if not SCENARIO.match(scenario):
            raise ListError(f"{where}:{n}: scenario {scenario!r} is not letters, digits, _, . and -")
        if not PLATFORM.match(platform):
            raise ListError(f"{where}:{n}: platform {platform!r} is not a platform name without qualifier")
        allow = ()
        if len(w) == 5:
            key, _, value = w[4].partition("=")
            if key != "allow" or not value:
                raise ListError(f"{where}:{n}: {w[4]!r} is not allow=<status>[,<status>]")
            items = value.split(",")
            if any(i not in ALLOWED for i in items) or len(set(items)) != len(items):
                raise ListError(f"{where}:{n}: allow {value!r} is not {' or '.join(ALLOWED)} (each once)")
            allow = tuple(sorted(items))
        t = Test(root, path, scenario, platform, allow, n)
        if t.id in seen:
            raise ListError(f"{where}:{n}: {t.id} is also on line {seen[t.id]}")
        seen[t.id] = n
        out.append(t)
    return out


def read_tests(path):
    path = Path(path)
    return parse_tests(path.read_text(), str(path))


def groups(tests):
    """The twister runs of a list: {root: [Test]}, in the order of the roots. One run for each root."""
    return {r: [t for t in tests if t.root == r] for r in ROOTS if any(t.root == r for t in tests)}
