# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The runner of one model (scripts/tla/tlc.py) with a fake run_tlc.sh in a small copy of the repository.

The fake prints the output folder, the selection of the environment and the selected runs of each call. TLC never
runs."""

import shutil
import subprocess
import sys

import pytest

from probatrix.tlaplus.tests.mcfake import REAL, write_mc

RUNS = """M a pass states=3 depth=2 tags=slow,big
M b fail:Inv
M s1 pass tags=sensitivity base=a
N x probes
"""
FAKE_RUN_TLC = r"""#!/usr/bin/env bash
echo "run_tlc suite=$TLC_SUITE out=$TLC_OUT jobs=${TLC_JOBS:-} tags=${TLC_TAGS:-} args=$*"
mkdir -p "$TLC_OUT"
printf 'module\tconfig\texpected\tresult\tverdict\n' > "$TLC_OUT/results.tsv"
for id in "$@"; do
	v="as expected"; [ "$id" = "${FAKE_BAD:-}" ] && v="UNEXPECTED (pass)"
	printf '%s\t%s\tx\tx\t%s\n' "${id%%:*}" "${id#*:}" "$v" >> "$TLC_OUT/results.tsv"
done
[ -n "${TLC_PROGRESS:-}" ] && echo "progress=$TLC_PROGRESS"
[ -n "${TLC_COLOR:-}" ] && echo "color=$TLC_COLOR"
exit "${FAKE_STATUS:-0}"
"""


@pytest.fixture
def repo(tmp_path):
    write_mc(tmp_path, RUNS)
    shutil.copy(REAL / "scripts/tla/tlc.py", tmp_path / "scripts/tla/tlc.py")
    fake = tmp_path / "scripts/tla/run_tlc.sh"
    fake.write_text(FAKE_RUN_TLC)
    fake.chmod(0o755)
    return tmp_path


def tlc(repo, *args, **env):
    r = subprocess.run([sys.executable, str(repo / "scripts/tla/tlc.py"), *args], capture_output=True, text=True,
                       env={"PATH": "/usr/bin:/bin", "TLC_OUT_ROOT": str(repo / "out"), **env})
    calls = [ln for ln in r.stdout.splitlines() if ln.startswith("run_tlc ")]
    return r.returncode, calls, r.stdout + r.stderr


def test_the_lists(repo):
    assert tlc(repo, "--list")[2].split() == ["M", "N"]
    assert tlc(repo, "--list", "M")[2].split() == ["a", "b", "s1"]       # the configs of all sets
    status, _, text = tlc(repo, "--list", "X")
    assert status == 2 and "no model X" in text


def test_a_model_runs_its_runs_without_the_sensitivity_runs(repo):
    status, calls, _ = tlc(repo, "M", TLC_TAGS="x")              # the selection of the shell does not count
    assert status == 0 and calls == [f"run_tlc suite=mc out={repo}/out/M jobs= tags= args=M:a M:b"]
    _, calls, _ = tlc(repo, "M", "--tag", "sensitivity", "--jobs", "3")
    assert calls == [f"run_tlc suite=mc out={repo}/out/M jobs=3 tags= args=M:s1"]


def test_the_tags_select_the_runs_of_the_model(repo):
    assert tlc(repo, "--list-tags")[2].split() == ["big", "sensitivity", "slow"]
    _, calls, _ = tlc(repo, "M", "--exclude-tag", "slow")
    assert calls == [f"run_tlc suite=mc out={repo}/out/M jobs= tags= args=M:b"]
    _, calls, _ = tlc(repo, "M", "--tag", "big", "--tag", "other")
    assert calls == [f"run_tlc suite=mc out={repo}/out/M jobs= tags= args=M:a"]
    _, calls, _ = tlc(repo, "M", "--tag", "big", "--tag", "sensitivity")
    assert calls == [f"run_tlc suite=mc out={repo}/out/M jobs= tags= args=M:a M:s1"]


def test_the_configs_give_one_call_also_with_a_sensitivity_run(repo):
    _, calls, _ = tlc(repo, "M", "--config", "s1", "--config", "b", "--config", "b")
    assert calls == [f"run_tlc suite=mc out={repo}/out/M jobs= tags= args=M:s1 M:b"]
    _, calls, _ = tlc(repo, "M", "--config", "a", "--out", str(repo / "elsewhere"))
    assert calls == [f"run_tlc suite=mc out={repo}/elsewhere/M jobs= tags= args=M:a"]


@pytest.mark.parametrize("args, message", [
    (["X"], "no model X"),
    (["M", "--config", "zz"], "M has no config zz"),
    (["M", "--config", "a", "--tag", "slow"], "not both"),
    (["M", "--config", "a", "--exclude-tag", "slow"], "not both"),
    (["M", "--tag", "nope"], "M has no runs with these tags"),
    (["N", "--tag", "sensitivity"], "N has no runs with these tags"),
    (["--set", "sensitivity"], "unrecognized arguments: --set"),
])
def test_errors(repo, args, message):
    status, calls, text = tlc(repo, *args)
    assert status == 2 and calls == [] and message in text


def test_progress_sets_tlc_progress(repo):
    assert "progress=1" in tlc(repo, "M", "-p")[2] and "progress=1" in tlc(repo, "M", "--progress")[2]
    assert "progress=" not in tlc(repo, "M")[2]


def test_disable_colors_sets_tlc_color_never(repo):
    status, _, text = tlc(repo, "M", "--disable-colors")
    assert status == 0 and "color=never" in text and "\x1b[" not in text
    assert "color=" not in tlc(repo, "M")[2]


def test_the_status_of_run_tlc_is_the_status(repo):
    assert tlc(repo, "M", FAKE_STATUS="1")[0] == 1


def test_the_completion(repo):
    assert "compdef _tlc tlc" in tlc(repo, "--completion", "zsh")[2]
    assert "complete -F _tlc tlc" in tlc(repo, "--completion", "bash")[2]


@pytest.mark.skipif(shutil.which("bash") is None, reason="no bash")
def test_the_bash_completion_gives_the_models_and_the_configs(repo, tmp_path):
    cmd = tmp_path / "tlc"
    cmd.write_text(f"#!/bin/sh\nexec {sys.executable} {repo}/scripts/tla/tlc.py \"$@\"\n")
    cmd.chmod(0o755)
    script = f"""source <({cmd} --completion bash)
COMP_WORDS=({cmd} ""); COMP_CWORD=1; _tlc; echo "${{COMPREPLY[*]}}"
COMP_WORDS=({cmd} M --config ""); COMP_CWORD=3; _tlc; echo "${{COMPREPLY[*]}}"
COMP_WORDS=({cmd} M --exclude-tag ""); COMP_CWORD=3; _tlc; echo "${{COMPREPLY[*]}}"
"""
    out = subprocess.run(["bash", "-c", script], capture_output=True, text=True).stdout.splitlines()
    assert out == ["M N", "a b s1", "big sensitivity slow"]
