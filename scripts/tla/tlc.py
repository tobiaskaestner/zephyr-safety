#!/usr/bin/env python3
# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0

"""Run TLC on the runs of one model of spec/tla/verification/mc (the files mc.yaml).

The CMake project of the checks (spec/tla/verification) writes the wrapper <build>/tlc, which calls this script with
the jar, Java and Python of the configure step. Each run goes through scripts/tla/run_tlc.sh, so each result is
compared with the expected result and the recorded counts of its run.

Usage:
  tlc <model>                                the runs of the model, without the sensitivity runs
  tlc <model> --config <c> [--config <c>]    these runs (also a sensitivity run, with its expected result)
  tlc <model> --tag sensitivity              the sensitivity runs of the model (an opt-in tag)
  tlc <model> --exclude-tag slow             the runs without the tag slow (--tag: only the runs with the tag)
  tlc --list                                 the models
  tlc --list <model>                         the configs of the model (each config file has a run)
  tlc --list-tags                            the tags of the runs
  tlc --completion zsh|bash                  the shell completion of tlc: source <(tlc --completion zsh)

Options: --progress or -p (print the progress of each run while TLC runs: the distinct states about once a minute,
with the percent of the recorded states), --disable-colors (no colors; also with NO_COLOR, and without a terminal),
--jobs <n> (TLC processes at the same time, default TLC_JOBS or 1), --out <dir> (default: TLC_OUT_ROOT of the wrapper
or <spec>/build, then the model name).

Environment: TLA2TOOLS (the pinned jar, required), JAVA, PYTHON (the wrapper sets them), TLC_JOBS, TLC_OUT_ROOT.
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
SPEC = TOOLS.parent.parent / "spec" / "tla"
SUITE = SPEC / "verification" / "mc"
sys.path.insert(0, str(TOOLS))

import mc_runs  # noqa: E402

ZSH = r"""#compdef tlc
# The completion of tlc (scripts/tla/tlc.py): the models, and the configs of the model after --config.
_tlc() {
  local cmd=${words[1]} state line
  local -a models configs
  _arguments -s \
    '*--config[a config of the model]:config:->config' \
    '*--tag[only the runs with this tag]:tag:->tag' \
    '*--exclude-tag[not the runs with this tag]:tag:->tag' \
    '--list-tags[the tags of the runs]' \
    '(-p --progress)'{-p,--progress}'[print the progress of each run]' \
    '--disable-colors[no colors in the output]' \
    '--jobs[TLC processes at the same time]:jobs:' \
    '--out[the output folder]:folder:_files -/' \
    '--list[the models, or the configs of a model]' \
    '--completion[the shell completion]:shell:(zsh bash)' \
    '1:model:->model'
  case $state in
    model)
      models=(${(f)"$($cmd --list 2>/dev/null)"})
      _describe model models ;;
    config)
      configs=(${(f)"$($cmd --list ${line[1]} 2>/dev/null)"})
      _describe config configs ;;
    tag)
      local -a tags
      tags=(${(f)"$($cmd --list-tags 2>/dev/null)"})
      _describe tag tags ;;
  esac
}
compdef _tlc tlc
"""

BASH = r"""# The completion of tlc (scripts/tla/tlc.py): the models, and the configs of the model after --config.
_tlc() {
  local cur=${COMP_WORDS[COMP_CWORD]} prev=${COMP_WORDS[COMP_CWORD-1]} cmd=${COMP_WORDS[0]} model= i
  for ((i = 1; i < COMP_CWORD; i++)); do
    case ${COMP_WORDS[i]} in
      -*) ;;
      *) case ${COMP_WORDS[i-1]} in --config|--tag|--exclude-tag|--jobs|--out|--completion) ;;
         *) model=${COMP_WORDS[i]}; break ;; esac ;;
    esac
  done
  case $prev in
    --config) COMPREPLY=($(compgen -W "$("$cmd" --list "$model" 2>/dev/null)" -- "$cur")); return ;;
    --tag|--exclude-tag) COMPREPLY=($(compgen -W "$("$cmd" --list-tags 2>/dev/null)" -- "$cur")); return ;;
    --completion) COMPREPLY=($(compgen -W "zsh bash" -- "$cur")); return ;;
    --jobs) return ;;
    --out) COMPREPLY=($(compgen -d -- "$cur")); return ;;
  esac
  if [[ $cur == -* ]]; then
    local opts="--config --tag --exclude-tag --progress --disable-colors --jobs --out --list --list-tags"
    opts+=" --completion --help"
    COMPREPLY=($(compgen -W "$opts" -- "$cur"))
  elif [[ -z $model ]]; then
    COMPREPLY=($(compgen -W "$("$cmd" --list 2>/dev/null)" -- "$cur"))
  fi
}
complete -F _tlc tlc
"""


def fail(text, status=2):
    print(f"tlc: {text}", file=sys.stderr)
    sys.exit(status)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="tlc", description=__doc__.split("\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog="\n".join(__doc__.split("\n")[5:]))
    ap.add_argument("model", nargs="?", help="a model of verification/mc (a module with runs)")
    ap.add_argument("--config", action="append", default=[], help="a config of the model (more than once: more runs)")
    ap.add_argument("--tag", action="append", default=[],
                    help="only the runs with this tag (more than once: any); --tag sensitivity: the sensitivity runs")
    ap.add_argument("--exclude-tag", action="append", default=[], help="not the runs with this tag")
    ap.add_argument("-p", "--progress", action="store_true",
                    help="print the progress of each run while TLC runs (TLC_PROGRESS=1 of run_tlc.sh)")
    ap.add_argument("--disable-colors", action="store_true",
                    help="no colors in the output (TLC_COLOR=never of run_tlc.sh; NO_COLOR has the same effect)")
    ap.add_argument("--jobs", type=int, help="TLC processes at the same time (default: TLC_JOBS or 1)")
    ap.add_argument("--out", type=Path, help="the output folder")
    ap.add_argument("--list", action="store_true", help="the models, or with a model its configs")
    ap.add_argument("--list-tags", action="store_true", help="the tags of the runs")
    ap.add_argument("--completion", choices=("zsh", "bash"), help="print the shell completion")
    args = ap.parse_args(argv)

    if args.completion:
        print(ZSH if args.completion == "zsh" else BASH, end="")
        return 0
    try:
        runs = mc_runs.runs(SUITE)
    except mc_runs.RunError as e:
        fail(str(e))
    if args.list_tags:
        print("\n".join(sorted({t for r in runs for t in r.tags})))
        return 0
    models = list(dict.fromkeys(r.module for r in runs))
    if args.list:
        if args.model is None:
            print("\n".join(models))
        elif args.model in models:
            print("\n".join(r.config for r in runs if r.module == args.model))
        else:
            fail(f"no model {args.model} (tlc --list gives the models)")
        return 0
    if args.model is None:
        ap.error("give a model (tlc --list gives the models)")
    if args.model not in models:
        fail(f"no model {args.model} (tlc --list gives the models)")
    mine = {r.config: r for r in runs if r.module == args.model}
    if args.config:
        unknown = [c for c in args.config if c not in mine]
        if unknown:
            fail(f"{args.model} has no config {', '.join(unknown)} (tlc --list {args.model} gives them)")
        if args.tag or args.exclude_tag:
            fail("give --config or --tag/--exclude-tag, not both: a config selects its run")
        selected = [mine[c] for c in dict.fromkeys(args.config)]
    else:
        selected = mc_runs.select(mine.values(), args.tag, args.exclude_tag)
        if not selected:
            fail(f"{args.model} has no runs with these tags" if args.tag or args.exclude_tag else
                 f"{args.model} has only runs with an opt-in tag ({', '.join(mc_runs.OPT_IN)}): give --tag")

    root = args.out or Path(os.environ.get("TLC_OUT_ROOT") or SPEC / "build")
    colors = not args.disable_colors and sys.stdout.isatty() and not os.environ.get("NO_COLOR") \
        and os.environ.get("TLC_COLOR", "auto") != "never"
    ids = [r.id for r in selected]
    out = root / args.model
    # The ids select the runs, also a run with an opt-in tag: no selection of the caller by tags or folder.
    env = {k: v for k, v in os.environ.items() if k not in ("TLC_TAGS", "TLC_EXCLUDE_TAGS", "TLC_FOLDER")}
    env.update(TLC_SUITE="mc", TLC_OUT=str(out))
    if args.jobs:
        env["TLC_JOBS"] = str(args.jobs)
    if args.progress:
        env["TLC_PROGRESS"] = "1"
    if args.disable_colors:
        env["TLC_COLOR"] = "never"
    env.setdefault("PYTHON", sys.executable)
    head = f"tlc: {len(ids)} run{'s' if len(ids) != 1 else ''}, output {out}"
    print(f"\033[1m{head}\033[0m" if colors else head, flush=True)
    return subprocess.run([str(TOOLS / "run_tlc.sh"), *ids], env=env, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())
