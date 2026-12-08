# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The list files of the kind cbmc, in tests/kernel/unit/sem/cbmc/.

configs.txt     <fn> <poll|nopoll> <lp64|ilp32> <rtc|nortc> <failed>
                The 16 configurations. failed: the ids of the properties of the original sem.c that fail on
                purpose, comma separated, or "-". The id of the point is <fn>-<poll>-<model>-<rtc>.
reach.txt       <fn> <poll|nopoll> <lp64|ilp32> <rtc|nortc> <message of the probe>
                The vacuity probes of each configuration. The message is the rest of the line.
mutants.txt     <name> <give|take> <zephyr commit> <killed|survived|not-applicable>
                The code mutants of sem.c (the edits are in mutants.py). The id of the point is the name.

Blank lines and lines that start with "#" are comments. mutants.py reads configs.txt and mutants.txt, and the adapter reads the lists with this parser: one source for the
tool and the kind. The build (CMake) only makes results and reads no list. The rules of this parser:

- A line has the number of fields of its file, and each field has an allowed value.
- The point ids are unique. A probe belongs to a configuration of configs.txt (check_probes) and is
  listed once for it.
- The text must end with a newline.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

FNS = ("give", "take")
POLLS = ("poll", "nopoll")
MODELS = ("lp64", "ilp32")
RTCS = ("rtc", "nortc")
VERDICTS = ("killed", "survived", "not-applicable")
COMMIT = re.compile(r"^[0-9a-f]{40}$")
PROPERTY = re.compile(r"^[A-Za-z0-9_.\-]+$")


class ListError(ValueError):
    """A list file with an error. The text starts with the file and the line number."""


@dataclass(frozen=True)
class Config:
    fn: str
    poll: str
    model: str
    rtc: str
    failed: tuple = ()          # the ids of the properties that fail on purpose, sorted
    lineno: int = 0

    @property
    def id(self):
        return f"{self.fn}-{self.poll}-{self.model}-{self.rtc}"

    @property
    def key(self):
        return (self.fn, self.poll, self.model, self.rtc)

    @property
    def axes(self):
        return {"fn": self.fn, "poll": self.poll, "model": self.model, "rtc": self.rtc}

    @property
    def expected(self):
        """The expected failed set as the text that a value has: ids with commas, or "-"."""
        return failed_text(self.failed)


@dataclass(frozen=True)
class Mutant:
    name: str
    fn: str
    commit: str
    expected: str
    lineno: int = 0

    @property
    def id(self):
        return self.name


@dataclass(frozen=True)
class Probes:
    """The probes of the reach list, by configuration key (fn, poll, model, rtc): {key: [messages]}."""
    by_config: dict = field(default_factory=dict)


def failed_text(items):
    """The text of a set of failed properties or probes: sorted, joined with commas, "-" for none."""
    return ",".join(sorted(items)) or "-"


def _lines(text, where):
    if text and not text.endswith("\n"):
        raise ListError(f"{where}: the last line has no newline")
    for n, raw in enumerate(text.split("\n")[:-1] if text else [], 1):
        words = raw.split()
        if words and not words[0].startswith("#"):
            yield n, raw, words


def _config_key(words, where, n):
    fn, poll, model, rtc = words[:4]
    for value, allowed, what in ((fn, FNS, "fn"), (poll, POLLS, "poll"), (model, MODELS, "model"),
                                 (rtc, RTCS, "rtc")):
        if value not in allowed:
            raise ListError(f"{where}:{n}: {what} {value!r} is not one of {', '.join(allowed)}")
    return fn, poll, model, rtc


def parse_configs(text, where="configs.txt"):
    out, seen = [], {}
    for n, _, w in _lines(text, where):
        if len(w) != 5:
            raise ListError(f"{where}:{n}: {len(w)} fields, a line has <fn> <poll> <model> <rtc> <failed>")
        key = _config_key(w, where, n)
        failed = () if w[4] == "-" else tuple(sorted(w[4].split(",")))
        if any(not PROPERTY.match(f) for f in failed) or len(set(failed)) != len(failed):
            raise ListError(f"{where}:{n}: failed {w[4]!r} is not '-' or property ids with commas, each once")
        c = Config(*key, failed, n)
        if c.id in seen:
            raise ListError(f"{where}:{n}: {c.id} is also on line {seen[c.id]}")
        seen[c.id] = n
        out.append(c)
    return out


def parse_mutants(text, where="mutants.txt"):
    out, seen = [], {}
    for n, _, w in _lines(text, where):
        if len(w) != 4:
            raise ListError(f"{where}:{n}: {len(w)} fields, a line has <name> <fn> <commit> <verdict>")
        name, fn, commit, verdict = w
        if not re.fullmatch(r"[a-z0-9][a-z0-9_]*", name):
            raise ListError(f"{where}:{n}: the name {name!r} is not lower case letters, digits and _")
        if fn not in FNS:
            raise ListError(f"{where}:{n}: fn {fn!r} is not one of {', '.join(FNS)}")
        if not COMMIT.match(commit):
            raise ListError(f"{where}:{n}: {commit!r} is not a full commit id (40 hex digits)")
        if verdict not in VERDICTS:
            raise ListError(f"{where}:{n}: the verdict {verdict!r} is not one of {', '.join(VERDICTS)}")
        if name in seen:
            raise ListError(f"{where}:{n}: {name} is also on line {seen[name]}")
        seen[name] = n
        out.append(Mutant(name, fn, commit, verdict, n))
    return out


def parse_probes(text, where="reach.txt"):
    out = {}
    for n, raw, w in _lines(text, where):
        if len(w) < 5:
            raise ListError(f"{where}:{n}: {len(w)} fields, a line has <fn> <poll> <model> <rtc> <message>")
        key = _config_key(w, where, n)
        message = raw.split(None, 4)[4].strip()
        got = out.setdefault(key, [])
        if message in got:
            raise ListError(f"{where}:{n}: the probe {message!r} is listed twice for {'-'.join(key)}")
        got.append(message)
    return Probes(out)


def check_probes(probes, configs, where="reach.txt"):
    """ListError if a probe is for a configuration that configs does not have, or a configuration has none."""
    keys = {c.key for c in configs}
    for key in probes.by_config:
        if key not in keys:
            raise ListError(f"{where}: probes for {'-'.join(key)}, which is not a configuration of the list")
    for c in configs:
        if c.key not in probes.by_config:
            raise ListError(f"{where}: no probe for the configuration {c.id}")


def _read(parse, path):
    path = Path(path)
    return parse(path.read_text(), str(path))


def read_configs(path):
    return _read(parse_configs, path)


def read_mutants(path):
    return _read(parse_mutants, path)


def read_probes(path):
    return _read(parse_probes, path)
