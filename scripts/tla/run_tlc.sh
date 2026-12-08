#!/usr/bin/env bash
# Copyright (c) 2026 inovex GmbH
# SPDX-License-Identifier: Apache-2.0
#
# Run TLC on the runs of the files mc.yaml below verification/mc/ (or of
# scripts/tla/selftest/mc.yaml) and compare each result with the expected
# result and the recorded counts. scripts/tla/mc_runs.py reads the files
# (format: scripts/schemas/tla/mc-schema.yaml) and gives the runs as lines.
#
# Usage: run_tlc.sh [<module>[:<config>] ...]
#   Without arguments, all selected runs run. With arguments, only the
#   selected runs of these modules (or these module:config runs) run.
#
# Environment:
#   TLA2TOOLS  path of tla2tools.jar, required. The hash must be the hash
#              in scripts/tla/tla2tools.sha256.
#   TLC_SUITE  mc (default) or selftest: the directory with the models and
#              the files mc.yaml.
#   TLC_FOLDER a folder below the suite directory, for example kernel or
#              kernel/sem: only the runs of the files mc.yaml in it and
#              below it. Default: all.
#   TLC_TAGS   tags, separated by spaces or commas: only the runs with at
#              least one of them (the key tags of a run). Default: all.
#              A run with the opt-in tag sensitivity runs only if
#              TLC_TAGS names the tag, or an argument <module>:<config>
#              names the run (scripts/tla/mc_runs.py, OPT_IN).
#   TLC_EXCLUDE_TAGS  tags: not the runs with one of them, for example
#              TLC_EXCLUDE_TAGS=slow.
#   TLC_OUT    output directory (default: <spec>/build/<suite>). For
#              each run: <module>_<config>.log. For all runs: summary.md,
#              results.tsv, runs.txt (the selected lines) and
#              tlc_report.xml (the results in the JUnit XML form, like
#              twister_report.xml: scripts/tla/tlc_report.py).
#   PYTHON     the Python of mc_runs.py (default: python3). It needs the
#              modules yaml and jsonschema.
#   JAVA       the Java of TLC (default: java on PATH).
#   TLC_PROGRESS  1: print the progress of each run while TLC runs (the
#              start, the initial states, the distinct states about once a
#              minute, with the percent of the recorded states, a violation
#              and the end), with the name of the run. Default: only the
#              result line of each run.
#   TLC_COLOR  auto (default), always or never: colors on the console (the
#              label of each run in its own color, the result green or
#              red). auto: colors only if the output is a terminal and
#              NO_COLOR is not set. The files have no colors.
#   TLC_WORKERS  number of TLC workers in one TLC process (default: 1).
#              Only 1 gives evidence: see the comment at the TLC command.
#   TLC_JOBS   number of TLC processes that run at the same time
#              (default: 1). Each process has its own -metadir and its
#              own java.io.tmpdir.
#   TLC_HEAP   Java heap of a line without heap= (for example 2g). Empty
#              (default): no -Xmx, the Java default or JAVA_TOOL_OPTIONS
#              applies. With TLC_JOBS > 1, the default is 2g.
#   TLC_MEM_BUDGET  with TLC_JOBS > 1: the sum of the heaps of the lines
#              that run at the same time (default: 16g). A line starts
#              only if its heap fits in the rest of the budget, or if no
#              other line runs.
#
# The line of a run (the output of mc_runs.py lines):
#
#   <module> <config> <expected> [<key>=<value> ...]
#
# <expected> is pass, probes, no-states, or detected:<property>,
# outside-aou:<property> or fail:<property> (each one expects TLC to report
# a violation of <property>; the result is then fail:<property>). The keys are the
# keys states, depth, trace, lasso, heap and repeat of the run (their
# meaning: scripts/schemas/tla/mc-schema.yaml).
#
# Exit status: 0 if each result is as expected, 1 if not, 2 on a setup
# error.

set -u

tools=$(cd "$(dirname "$0")" && pwd)
spec=$(cd "$tools/../../spec/tla" && pwd)
: "${TLA2TOOLS:?set TLA2TOOLS to the path of tla2tools.jar}"
suite=${TLC_SUITE:-mc}
# The models of the spec are below spec/tla. The selftest checks the tools,
# so it is next to this script.
case "$suite" in
mc) dir=$spec/verification/mc ;;
selftest) dir=$tools/selftest ;;
*) echo "run_tlc: TLC_SUITE must be mc or selftest" >&2; exit 2 ;;
esac
folder=${TLC_FOLDER:-}
out=${TLC_OUT:-$spec/build/$suite}
mkdir -p "$out"
listfile=$out/runs.txt
filter=()
tags=${TLC_TAGS:-} exclude=${TLC_EXCLUDE_TAGS:-}
for tag in ${tags//,/ }; do filter+=(--tag "$tag"); done
for tag in ${exclude//,/ }; do filter+=(--exclude-tag "$tag"); done
"${PYTHON:-python3}" "$tools/mc_runs.py" lines "$dir" ${folder:+--folder "$folder"} \
	"${filter[@]}" "$@" > "$listfile" || exit 2
workers=${TLC_WORKERS:-1}
color=${TLC_COLOR:-auto}
case "$color" in
auto) if [ -t 1 ] && [ -z "${NO_COLOR:-}" ] && [ "${TERM:-dumb}" != dumb ]; then color=always; else color=never; fi ;;
always|never) ;;
*) echo "run_tlc: TLC_COLOR must be auto, always or never" >&2; exit 2 ;;
esac
# The escape sequences of the colors (empty without colors). PALETTE: the
# colors of the labels of the runs, one after the other.
if [ "$color" = always ]; then
	C_OK=$'\e[32m' C_BAD=$'\e[1;31m' C_WARN=$'\e[33m' C_DIM=$'\e[2m' C_OFF=$'\e[0m'
	PALETTE=(36 35 34 33 96 95 94 93)
else
	C_OK='' C_BAD='' C_WARN='' C_DIM='' C_OFF=''
	PALETTE=()
fi
jobs=${TLC_JOBS:-1}
heap_default=${TLC_HEAP:-}
[ "$jobs" -gt 1 ] && [ -z "$heap_default" ] && heap_default=2g
budget=${TLC_MEM_BUDGET:-16g}

want=$(cut -d' ' -f1 "$tools/tla2tools.sha256")
have=$(sha256sum "$TLA2TOOLS" | cut -d' ' -f1)
if [ "$want" != "$have" ]; then
	echo "run_tlc: $TLA2TOOLS has the hash $have, expected $want" >&2
	exit 2
fi
if [ "$workers" != 1 ]; then
	echo "run_tlc: TLC_WORKERS=$workers: the results are not evidence (tlaplus issue #1445)" >&2
fi

mb() { # <size like 2g or 512m> -> megabytes
	case "$1" in
	*[gG]) echo $(( ${1%?} * 1024 )) ;;
	*[mM]) echo $(( ${1%?} )) ;;
	*) return 1 ;;
	esac
}
mb "$budget" > /dev/null || { echo "run_tlc: TLC_MEM_BUDGET must be like 16g" >&2; exit 2; }

# Read the selected lines.
SELECT=("$@")
selected() {
	[ ${#SELECT[@]} -eq 0 ] && return 0
	local arg
	for arg in "${SELECT[@]}"; do
		[ "$arg" = "$1" ] || [ "$arg" = "$1:$2" ] && return 0
	done
	return 1
}
L_MOD=() L_CFG=() L_EXP=() L_REST=()
while read -r module config expected rest; do
	case "$module" in ''|'#'*) continue ;; esac
	selected "$module" "$config" || continue
	for kv in $rest; do
		case "$kv" in
		states=[0-9]*|depth=[0-9]*|trace=[0-9]*|lasso=[0-9]*|lasso=stutter|repeat=[0-9]*) ;;
		heap=*) mb "${kv#heap=}" > /dev/null || { echo "run_tlc: $module $config: bad $kv" >&2; exit 2; } ;;
		*) echo "run_tlc: $module $config: unknown field $kv" >&2; exit 2 ;;
		esac
	done
	L_MOD+=("$module") L_CFG+=("$config") L_EXP+=("$expected") L_REST+=("$rest")
done < "$listfile"

if [ ${#L_MOD[@]} -eq 0 ]; then
	echo "run_tlc: no model selected" >&2
	exit 2
fi

mkdir -p "$out/rows"
rm -f "${out:?}"/rows/*

field() { # <rest> <key> -> value
	local kv
	for kv in $1; do
		case "$kv" in "$2="*) echo "${kv#*=}"; return ;; esac
	done
}

# TLC_PROGRESS=1: the lines of the TLC output that show the progress of a
# run, short and with the label of the run, while TLC runs. A Progress line
# gives the distinct states, and the percent of the recorded states if the
# run has them (a pass run is complete at about 100 %).
# The colors: the label in the color $3 (an SGR code, empty: none), and
# C_OK, C_WARN, C_DIM and C_OFF of the script.
progress() { # <label> <recorded distinct states or empty> <color of the label or empty>
	local p="[$1]"
	[ -n "${3:-}" ] && p=$'\e['"$3"'m'"$p${C_OFF:-}"
	awk -v p="$p" -v want="${2:-0}" -v ok="${C_OK:-}" -v warn="${C_WARN:-}" -v dim="${C_DIM:-}" \
		-v off="${C_OFF:-}" '
	function num(s) { gsub(/,/, "", s); return s + 0 }
	function say(s) { print p " " s; fflush() }
	/^Starting\.\.\./ { say("TLC started"); next }
	/^Finished computing initial states/ {
		s = $0; sub(/^Finished computing initial states: /, "", s); sub(/ at 2[0-9-]* [0-9:]*\.?$/, "", s)
		sub(/ generated$/, "", s)
		say("initial states: " s); next }
	/^Progress\(/ {
		t = $4; sub(/:$/, "", t)
		n = split($0, f, ", "); d = "?"; q = "?"
		for (i = 1; i <= n; i++) {
			if (f[i] ~ /distinct states found/) { d = f[i]; sub(/ distinct.*/, "", d) }
			if (f[i] ~ /states left on queue/) { q = f[i]; sub(/ states left.*/, "", q) }
		}
		s = dim t ":" off " " d " distinct states"
		if (want > 0) s = s sprintf(" (%d %% of the recorded %d)", 100 * num(d) / want, want)
		say(s ", " q " on the queue"); next }
	/^Checking temporal properties for the complete state space/ { say("checks the temporal properties"); next }
	/^Error: The behavior up to this point is/ || /behavior constitutes a counter-example/ { next }
	/is violated/ || /^Error:/ { s = $0; sub(/^Error: /, "", s); say(warn s off); next }
	/^Model checking completed/ { say(ok "completed" off); next }
	'
}

# The folder of <module>.tla: the suite folder, or the one folder below
# it that has the module (verification/mc/kernel/sem, verification/mc/arch/arm, ...). Module names
# are unique, so a line names the module only. A module in a sub-folder
# has its configurations in <sub-folder>/configs/.
module_dir() { # <module>
	if [ -f "$dir/$1.tla" ]; then echo "$dir"; return 0; fi
	local found
	mapfile -t found < <(find "$dir" -mindepth 2 -name "$1.tla" -not -path '*/configs/*')
	if [ ${#found[@]} -ne 1 ]; then
		echo "run_tlc: not one $1.tla below $dir" >&2
		return 1
	fi
	dirname "${found[0]}"
}

# Run one line. Write the result row to $out/rows/<index>.tsv and print
# the result line.
run_line() { # <index>
	local i=$1
	local module=${L_MOD[$i]} config=${L_CFG[$i]} expected=${L_EXP[$i]} rest=${L_REST[$i]}
	local name=${module}_${config}
	local mdir
	mdir=$(module_dir "$module") || mdir=$dir
	local cfg=$mdir/${name}.cfg
	[ "$mdir" = "$dir" ] || cfg=$mdir/configs/${name}.cfg
	local log=$out/${name}.log
	local heap repeat
	heap=$(field "$rest" heap)
	heap=${heap:-$heap_default}
	repeat=$(field "$rest" repeat)
	repeat=${repeat:-1}

	# One worker by default: TLC with more than one worker can miss states
	# and violations (tlaplus issue #1445, fixed after the pinned revision).
	# Only runs with one worker are evidence (scripts/tla/TOOLS.rst).
	# -fp 0: a fixed fingerprint function. Without it, TLC selects one at
	# random, and a reported trace can differ from run to run.
	# Each process has its own -metadir and java.io.tmpdir, so processes
	# that run at the same time share no files except the jar and the
	# modules, which they only read.
	tlc() { # <config file> <log file> <state directory> <label of the progress>
		local tmp=$out/tmp/${3##*/}
		mkdir -p "$tmp"
		run_java() {
			(cd "$mdir" && "${JAVA:-java}" -XX:+UseParallelGC ${heap:+-Xmx$heap} -Djava.io.tmpdir="$tmp" \
				-DTLA-Library="$spec/lib:$spec/arch/arm:$spec/kernel" \
				-cp "$TLA2TOOLS" tlc2.TLC -workers "$workers" -fp 0 -cleanup -noGenerateSpecTE \
				-metadir "$3" -config "$1" "$module.tla") 2>&1
		}
		if [ "${TLC_PROGRESS:-}" = 1 ]; then
			local label_color=
			[ ${#PALETTE[@]} -gt 0 ] && label_color=${PALETTE[$((i % ${#PALETTE[@]}))]}
			run_java "$@" | tee "$2" | progress "$4" "$(field "$rest" states)" "$label_color"
		else
			run_java "$@" > "$2"
		fi
		rm -rf "${3:?}" "${tmp:?}"
	}

	local start end secs r
	start=$(date +%s.%N)
	if [ "$expected" = probes ]; then
		# One run for each probe, without -continue: TLC stops at the first
		# (shortest) violation. With -continue, TLC writes a trace for each
		# state that violates a probe, and in a large model the log grows
		# without a useful limit.
		: > "$log"
		local inv one
		for inv in $(awk '/^INVARIANTS?/{f=1; next} /^[A-Z]+/{f=0} f && NF {print $1}' "$cfg"); do
			one=$out/${name}.$inv.cfg
			awk -v inv="$inv" '/^INVARIANTS?/{print "INVARIANT " inv; f=1; next}
				/^[A-Z]+/{f=0} !f' "$cfg" > "$one"
			tlc "$one" "$out/${name}.$inv.log" "$out/states/$name" "$pos/$total $module:$config $inv"
			cat "$out/${name}.$inv.log" >> "$log"
			rm -f "$one" "$out/${name}.$inv.log"
		done
	else
		tlc "$cfg" "$log" "$out/states/$name" "$pos/$total $module:$config"
		for ((r = 2; r <= repeat; r++)); do
			tlc "$cfg" "$out/${name}.r$r.log" "$out/states/$name.r$r" "$pos/$total $module:$config (run $r)"
		done
	fi
	end=$(date +%s.%N)
	secs=$(awk -v a="$start" -v b="$end" 'BEGIN { printf "%.1f", b - a }')

	count() { # <log> -> "<distinct> <depth>"
		local d p
		d=$(grep -oE '[0-9,]+ distinct states found' "$1" | tail -1 | cut -d' ' -f1)
		p=$(grep -oE 'depth of the complete state graph search is [0-9]+' "$1" | grep -oE '[0-9]+$' | sort -n | tail -1)
		echo "${d//,/} $p"
	}
	local distinct depth trace lasso calc actual violated result
	read -r distinct depth <<< "$(count "$log")"
	trace=$(grep -oE '^State [0-9]+:' "$log" | grep -oE '[0-9]+' | sort -n | tail -1)
	lasso=$(grep -oE '^Back to state [0-9]+' "$log" | grep -oE '[0-9]+$' | tail -1)
	grep -qE '^State [0-9]+: Stuttering' "$log" && lasso=stutter
	# The estimate of TLC that a fingerprint collision hid a state. TLC
	# prints it only for a run without an error.
	calc=$(grep -oE 'calculated \(optimistic\): +val = [-0-9.E]+' "$log" | tail -1 | grep -oE '[-0-9.E]+$')
	actual=$(grep -oE 'based on the actual fingerprints: +val = [-0-9.E]+' "$log" | tail -1 | grep -oE '[-0-9.E]+$')

	# A property that is an alias of an instance definition (Prop_X == WQ!X)
	# has the name of that definition in the TLC output: WQ!X. TLC 1.8.0
	# names one violated temporal property ("Temporal property X was
	# violated"). For more than one, it writes "Temporal properties were
	# violated", without a name.
	violated=$(grep -oE '(Invariant|Temporal propert(y|ies)|Action property) [A-Za-z_0-9!]* ?(is|was|were) violated' "$log" |
		sed -E 's/^(Invariant|Temporal propert(y|ies)|Action property) //; s/ ?(is|was|were) violated//; /^$/d' |
		sort -u | tr '\n' ' ')
	violated=${violated% }

	# TLC reports "No error has been found" also for a model without an
	# initial state (tlaplus issue #1475). Such a run checks nothing.
	if grep -q 'No error has been found' "$log" && [ -z "$violated" ]; then
		case "$distinct" in
		''|0) result=no-states ;;
		*) result=pass ;;
		esac
	elif [ -n "$violated" ]; then
		result="fail:${violated// /,}"
	elif grep -qE '^Error: Assumption .* is false' "$log"; then
		result=fail:Assume
	elif grep -q 'The first argument of Assert evaluated to FALSE' "$log"; then
		# A failed example test (verification/mc/<folder>/<Module>Test.tla). The log has the name
		# of the test, the value got and the value wanted.
		result=fail:Assert
	else
		result=error
	fi

	if [ "$expected" = probes ]; then
		# Each invariant of the configuration must be violated.
		local missing=""
		for inv in $(awk '/^INVARIANTS?/{f=1; next} /^[A-Z]+/{f=0} f && NF {print $1}' "$cfg"); do
			case " $violated " in *" $inv "*) ;; *) missing="$missing $inv" ;; esac
		done
		[ -z "$missing" ] && [ -n "$violated" ] && result=probes
		[ -n "$missing" ] && result="probes-not-reached:${missing# }"
	fi

	# Each repeated run must give the counts of the first run.
	for ((r = 2; r <= repeat; r++)); do
		if [ "$(count "$out/${name}.r$r.log")" != "$distinct $depth" ]; then
			result="irreproducible:run$r"
		fi
	done

	# The recorded counts. A difference is an unexpected result: the
	# state space changed, or the tool changed.
	local diffs="" key want got
	for key in states depth trace lasso; do
		want=$(field "$rest" "$key")
		[ -n "$want" ] || continue
		case $key in states) got=$distinct ;; depth) got=$depth ;; trace) got=$trace ;; lasso) got=$lasso ;; esac
		[ "$want" = "${got:-?}" ] || diffs="$diffs, $key ${got:-?} not $want"
	done

	# The result of an expected violation is fail:<property>, whatever the
	# reason of the violation (detected, outside-aou, fail).
	local verdict match=$expected
	case $expected in detected:* | outside-aou:*) match="fail:${expected#*:}" ;; esac
	if [ "$result" = "$match" ] && [ -z "$diffs" ]; then
		verdict="as expected"
	elif [ "$result" = "$match" ]; then
		verdict="UNEXPECTED (${diffs#, })"
	else
		verdict="UNEXPECTED ($result$diffs)"
	fi
	local vc=$C_OK
	[ "$verdict" = "as expected" ] || vc=$C_BAD
	printf '[%*d/%d] %-14s %-10s expected %-24s -> %s%s%s\n' "${#total}" "$pos" "$total" "$module" "$config" \
		"$expected" "$vc" "$verdict" "$C_OFF"
	local row
	row=$(printf '%s\t' "$module" "$config" "$expected" "$result" "$verdict" "${violated:--}" \
		"${distinct:-?}" "${depth:-?}" "${trace:--}" "${lasso:--}" "${calc:--}" "${actual:--}" \
		"$secs" "$workers")
	printf '%s%s\n' "$row" "${heap:--}" > "$out/rows/$i.tsv"
}

# The order of the start. With more than one process, the lines with the
# most recorded states start first, so the long lines do not wait at the
# end.
order=()
if [ "$jobs" -gt 1 ]; then
	while read -r _ i; do order+=("$i"); done < <(
		for i in "${!L_MOD[@]}"; do
			echo "$(field "${L_REST[$i]}" states) $i"
		done | awk '{ if (NF == 1) print 0, $1; else print }' | sort -s -k1,1nr)
else
	order=("${!L_MOD[@]}")
fi

declare -A RUNNING=() # pid -> heap in MB
used=0
limit=$(mb "$budget")
# pos: the number of the start of a run (1 to total). The labels of the
# progress and the result line show it as [pos/total].
total=${#order[@]}
pos=0
for i in "${order[@]}"; do
	pos=$((pos + 1))
	if [ "$jobs" -le 1 ]; then
		run_line "$i"
		continue
	fi
	h=$(field "${L_REST[$i]}" heap)
	need=$(mb "${h:-$heap_default}")
	# Wait for a free slot and for the memory of the line.
	while [ ${#RUNNING[@]} -ge "$jobs" ] ||
		{ [ ${#RUNNING[@]} -gt 0 ] && [ $((used + need)) -gt "$limit" ]; }; do
		wait -n -p done_pid
		used=$((used - RUNNING[$done_pid]))
		unset "RUNNING[$done_pid]"
	done
	run_line "$i" &
	RUNNING[$!]=$need
	used=$((used + need))
done
wait

# results.tsv and summary.md in the order of the runs.
status=0
{
	printf 'module\tconfig\texpected\tresult\tverdict\tviolated\tdistinct\tdepth\ttrace\tlasso\t'
	printf 'collision_calculated\tcollision_actual\tseconds\tworkers\theap\n'
	for i in "${!L_MOD[@]}"; do
		if [ -f "$out/rows/$i.tsv" ]; then
			cat "$out/rows/$i.tsv"
		else
			printf '%s\t%s\t%s\tmissing\tUNEXPECTED (no result)\t-\t?\t?\t-\t-\t-\t-\t0\t%s\t-\n' \
				"${L_MOD[$i]}" "${L_CFG[$i]}" "${L_EXP[$i]}" "$workers"
		fi
	done
} > "$out/results.tsv"
rm -rf "${out:?}/rows" "${out:?}/states" "${out:?}/tmp"
{
	echo "| Model | Expected | Result | Violated | Distinct states | Depth | Trace | Collision (calc. / actual) | Time | Workers |"
	echo "|---|---|---|---|---|---|---|---|---|---|"
	tail -n +2 "$out/results.tsv" | while IFS=$'\t' read -r m c e _ v vi d p t l ca ac s w _; do
		tr=$t
		[ "$l" != - ] && tr="$t (lasso $l)"
		echo "| $m $c | $e | $v | $vi | $d | $p | $tr | $ca / $ac | $s s | $w |"
	done
} > "$out/summary.md"
grep -q $'\tUNEXPECTED' "$out/results.tsv" && status=1
# The JUnit XML report. results.tsv holds the verdicts, so a report error
# does not change the exit status.
"${PYTHON:-python3}" "$tools/tlc_report.py" "$out" "$dir" --suite "$suite" --folder "$folder" \
	--tags "$tags" --exclude-tags "$exclude" --jar-hash "$have" ||
	echo "run_tlc: no tlc_report.xml (the results are in results.tsv)" >&2

# The total line: the number of the runs as expected, or the unexpected runs.
bad=$(awk -F'\t' 'NR > 1 && $5 ~ /^UNEXPECTED/ { printf "%s%s:%s", n++ ? ", " : "", $1, $2 }' "$out/results.tsv")
if [ -z "$bad" ]; then
	printf '%s%d of %d runs as expected%s (%s)\n' "$C_OK" "$total" "$total" "$C_OFF" "$out/summary.md"
else
	nbad=$(grep -c $'\tUNEXPECTED' "$out/results.tsv")
	printf '%s%d of %d runs UNEXPECTED: %s%s (%s)\n' "$C_BAD" "$nbad" "$total" "$bad" "$C_OFF" "$out/summary.md"
fi
exit $status
