# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""The tools of a TLC run in a lab space: the jar archive and the JDK.

Two keys of .lab/config say where they are (a relative path is relative to the lab folder):

    [tlaplus]
    archive = /wrk/z/lab-tla/archive       the jar archive: <archive>/tla2tools/sha256-<hash>/tla2tools.jar
    java_home = /wrk/z/lab-tla/jdk/current the JDK: <java_home>/bin/java

The jar of a run is the jar of the pin of its commit (scripts/tla/tla2tools.sha256). A jar that a new download
gives is not that jar (the tag v1.8.0 is a rolling pre-release), so the archive keeps each jar under its hash
and the run takes the jar from there. The hash is checked before the run.

    resolve(lab, archive, java_home)   the two paths; ToolError with a clear text if a key is missing
    pin(repo)                          the sha256 of the pinned jar of the working tree of repo
    jar_path(archive, want)            the path of the archived jar of a hash
    check(lab, repo, archive, java_home)  [(status, what, text)] for the pre-flight check (ok / fail)
    java_info(java_home, env)          the version lines of the JDK
"""

import hashlib
import os
import subprocess
from pathlib import Path

PIN_FILE = Path("scripts") / "tla" / "tla2tools.sha256"
HOME_NAME = "tlc-home"          # <lab>/.lab/tlc-home: the user.home of TLC (it holds .tlaplus/esc.txt)


class ToolError(Exception):
    """A tool of the TLC run is missing or wrong. The text says what to do."""


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def resolve(lab, archive=None, java_home=None):
    """(archive, java_home) as Paths: the arguments, else the keys [tlaplus] archive and java_home of the lab
    space. ToolError if one is not set."""
    archive = Path(archive).expanduser() if archive else (lab.tlaplus_archive if lab else None)
    java_home = Path(java_home).expanduser() if java_home else (lab.tlaplus_java_home if lab else None)
    where = f"{lab.config_file}" if lab else "the lab space (there is none here)"
    for name, value, option in (("archive", archive, "--archive"), ("java_home", java_home, "--java-home")):
        if value is None:
            raise ToolError(f"no [tlaplus] {name} in {where}: add the line '{name} = <path>' to the section "
                            f"[tlaplus] (or give {option})")
    return archive, java_home


def pin(repo):
    """The sha256 of the pinned jar (the working tree of repo, which is clean and at the commit of the run)."""
    f = Path(repo) / PIN_FILE
    try:
        return f.read_text().split()[0]
    except (OSError, IndexError):
        raise ToolError(f"{f}: no pin of the TLC jar") from None


def jar_path(archive, want):
    return Path(archive) / "tla2tools" / f"sha256-{want}" / "tla2tools.jar"


def java_info(java_home, env=None):
    """(version line, runtime line) of the JDK (the lines of `java -version` without the notice of
    JAVA_TOOL_OPTIONS), or ToolError."""
    java = Path(java_home) / "bin" / "java"
    try:
        r = subprocess.run([str(java), "-version"], capture_output=True, text=True, env=env)
    except OSError as e:
        raise ToolError(f"{java}: {e}") from None
    lines = [ln for ln in (r.stderr or r.stdout).splitlines() if "JAVA_TOOL_OPTIONS" not in ln]
    if r.returncode != 0 or not lines:
        raise ToolError(f"{java} -version gave status {r.returncode}")
    return lines[0], (lines[1] if len(lines) > 1 else "")


def check_jar(archive, want):
    """The path of the archived jar of the hash want. ToolError if it is missing or has another hash."""
    jar = jar_path(archive, want)
    if not jar.is_file():
        raise ToolError(f"no archived jar with the hash {want}: {jar} does not exist")
    have = sha256_file(jar)
    if have != want:
        raise ToolError(f"{jar} has the hash {have}, the pin is {want}")
    return jar


def check(lab, repo, archive=None, java_home=None):
    """The checks of the tools for the pre-flight: [(status, what, text)]. It does not stop at the first."""
    out = []
    try:
        archive, java_home = resolve(lab, archive, java_home)
    except ToolError as e:
        return [("fail", "tlaplus tools", str(e))]
    try:
        want = pin(repo)
        out.append(("ok", "jar pin", want[:12]))
        out.append(("ok", "jar", str(check_jar(archive, want))))
    except ToolError as e:
        out.append(("fail", "jar", str(e)))
    try:
        out.append(("ok", "java", java_info(java_home)[0]))
    except ToolError as e:
        out.append(("fail", "java", str(e)))
    return out


def prepare_home(folder):
    """Make the user.home of TLC below folder (with .tlaplus/esc.txt: NO_STATISTICS, so TLC sends no statistics
    and does no DNS lookup for them). Return it."""
    home = Path(folder)
    esc = home / ".tlaplus" / "esc.txt"
    esc.parent.mkdir(parents=True, exist_ok=True)
    if not esc.is_file():
        esc.write_text("NO_STATISTICS\n")
    return home


def java_env(java_home, home, tmp, gc_threads, heap=None, base=None):
    """The environment of the Java processes: the JDK first in PATH and JAVA_TOOL_OPTIONS with user.home, the
    temporary folder and the number of GC threads (heap: also -Xmx)."""
    env = dict(os.environ if base is None else base)
    env["PATH"] = f"{Path(java_home) / 'bin'}{os.pathsep}{env.get('PATH', '')}"
    env["JAVA_TOOL_OPTIONS"] = (f"-Duser.home={home} -Djava.io.tmpdir={tmp} -XX:ParallelGCThreads={gc_threads}"
                                + (f" -Xmx{heap}" if heap else ""))
    return env
