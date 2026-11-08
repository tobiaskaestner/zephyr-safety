# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The reader of the Kconfig values of the model configurations (scripts/tla/kconfig_map.py, kconfig.yaml)."""

import importlib.util
import sys

import pytest

from probatrix.tlaplus.tests.mcfake import REAL

TOOL = REAL / "scripts/tla/kconfig_map.py"


@pytest.fixture(scope="module")
def kmap():
    sys.path.insert(0, str(TOOL.parent))
    s = importlib.util.spec_from_file_location("kconfig_map_under_test", TOOL)
    mod = importlib.util.module_from_spec(s)
    s.loader.exec_module(mod)
    return mod


@pytest.fixture
def library(tmp_path):
    for d, name in (("lib", "Timeout"), ("kernel", "KSem")):
        (tmp_path / d).mkdir(exist_ok=True)
        (tmp_path / d / f"{name}.tla").write_text("")
    return tmp_path


def read(kmap, tmp_path, library, text):
    path = tmp_path / "kconfig.yaml"
    path.write_text(text)
    return kmap.read(path, library)


def test_the_file_of_the_repository(kmap):
    symbols = kmap.read()
    poll = symbols["CONFIG_POLL"]
    assert [(v.value, v.constants, v.checked) for v in poll] == [("y", {"Poll": "TRUE"}, True),
                                                                  ("n", {"Poll": "FALSE"}, True)]
    heap = symbols["CONFIG_TIMEOUT_HEAP_MAX_ENTRIES"][0]
    assert heap.constants == {"HeapCapacity": "3", "Backend": '"MINHEAP"'}
    wheel = symbols["CONFIG_TIMEOUT_BACKEND_WHEEL"][0]
    assert not wheel.checked and wheel.reason.startswith("Not in the model yet")
    assert list(symbols["CONFIG_MP_MAX_NUM_CPUS"][i].value for i in (0, 1)) == ["1", "2"]


GOOD = """symbols:
  CONFIG_A:
    modules: [KSem, Timeout]
    kind: behavior
    values:
      y: {Poll: "TRUE"}
      n:
        not-checked: the reason
"""


def test_a_good_file(kmap, tmp_path, library):
    got = read(kmap, tmp_path, library, GOOD)
    assert [(v.symbol, v.value, v.constants, v.reason) for v in got["CONFIG_A"]] == [
        ("CONFIG_A", "y", {"Poll": "TRUE"}, ""), ("CONFIG_A", "n", {}, "the reason")]


@pytest.mark.parametrize("old, new, message", [
    ('y: {Poll: "TRUE"}', "y: {Poll: TRUE}", "True is not of type 'string'"),
    ('y: {Poll: "TRUE"}', 'y: {Poll: "TRUE"}\n      1: {Poll: "TRUE"}', "the key 1 is not a text"),
    ('y: {Poll: "TRUE"}', 'y: {Poll: "TRUE"}\n      y: {Poll: "FALSE"}', "the key 'y' is given twice"),
    ("not-checked: the reason", "not-checked: the reason\n        Poll: \"TRUE\"", "'Poll' was unexpected"),
    ('y: {Poll: "TRUE"}', "y: {}", "is not valid under any"),
    ("kind: behavior", "kind: 2", "2 is not one of"),
    ("    kind: behavior\n", "", "'kind' is a required property"),
    ("CONFIG_A:", "A:", "'A' does not match"),
    ("[KSem, Timeout]", "[KSem, Nope]", "Nope is not a module of the library"),
])
def test_the_errors(kmap, tmp_path, library, old, new, message):
    assert old in GOOD
    with pytest.raises(kmap.KconfigMapError, match=message):
        read(kmap, tmp_path, library, GOOD.replace(old, new, 1))
