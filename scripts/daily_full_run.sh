#!/usr/bin/env bash
# scripts/daily_full_run.sh — the once-a-day breadth run (FH-DAILY-FULL-RUN, owner 2026-11-08:
# "also on the daily launcher run we also need to run the full gates and fork tests"). Eternia's
# daily run (`tool/daily/full_run.dart`, row QA-DAILY-RUN-HERMES-STEPS) calls it, so one scheduled
# run covers both repos. It is a COMMAND, not a hook, and never pushes anything.
#
# Steps, in order, each its own log (`<out>/<step>.log`, ending `EXIT=<code>`) and timeout:
#   suite     the whole fork suite, every file once, up to 20 files in one process:
#             `scripts/run_tests_bundled.sh --scope features`, minus the upstream skip list
#             (`tests/fixtures/upstream_skip_list.txt`: P0 freeze files, proven reds, ADR 0015 unused
#             features). A file red in its group runs again alone; green there, the summary names it
#             for `scripts/test_bundles_unbundled.txt`.
#   gates     the prepush queue and text gates, in full (`scripts/prepush.sh --list-gates`)
#   doc-cite  `scripts/doc_cite_adjacency.py --exclude archive --exclude planned`
#   tooling   every whole-tree gate: `scripts/run_tests.sh tests/tooling`
# Every pytest step (suite, gates, tooling) also times each test: `<out>/<step>.timings.json`
# holds every test's node id, seconds and outcome, slowest first, and every test that started but never
# finished (hung, or killed at a timeout); the summary names those, every test over
# `SLOW_TEST_SECONDS` and the slowest few (`scripts/daily_test_timings.py`).
# Every step runs even after a red. The run ends with a summary (`<out>/summary.txt` too) naming
# each red, its log, the red test files the log names, and the row it owes: every red is filed
# into its domain queue and fixed the same day, whether or not it was already on main.
#
# Usage:
#   scripts/daily_full_run.sh [--out=<dir>]          # default _lane_logs/daily-<UTC date>
#   scripts/daily_full_run.sh --dry-run [--out=<dir>]  # print the steps, run nothing
#   scripts/daily_full_run.sh --only=<step>[,<step>]   # a subset, same logs and summary
# Exit: 0 every step green · 1 any red or timeout · 2 usage.
#
# Environment:
#   DAILY_<STEP>_TIMEOUT  whole seconds (STEP = SUITE, GATES, DOC_CITE, TOOLING).
#   DAILY_JOBS            the runner's workers (default: what is free when the run starts, _free_jobs).
#   DAILY_RUNNER / DAILY_PYTHON   the test runner of every step (default scripts/run_tests_bundled.sh for the suite,
#                         scripts/run_tests.sh for the others) and the doc-cite and timings interpreter;
#                         HERMES_TEST_PM_PYTHON (scripts/_managed_node_path.sh), the managed
#                         node/pnpm resolver's.

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$REPO_ROOT" || exit 2

STEPS=(suite gates doc-cite tooling)
# A step's timeout (bash 3.2 has no associative arrays: macOS runs this too).
_timeout_of() {
  case "$1" in
    suite) echo "${DAILY_SUITE_TIMEOUT:-5400}" ;;
    gates) echo "${DAILY_GATES_TIMEOUT:-300}" ;;
    doc-cite) echo "${DAILY_DOC_CITE_TIMEOUT:-120}" ;;
    tooling) echo "${DAILY_TOOLING_TIMEOUT:-2400}" ;;
  esac
}
# A stale activation would restart each step under run-in-hermes-env, which writes into the real
# Hermes home; run_tests.sh takes this for that second pass and refuses instead.
export __HERMES_TESTS_REEXEC=1

# One worker per idle processor and GB of free memory, read once: 4 processors and 8 GB stay free, and a
# memory cap on this run counts too. At least 4. Where the system does not say (macOS, Git Bash): 12,
# or the processors when fewer.
_free_jobs() {
  local cores idle="" gb cap dir
  cores="$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 4)"
  gb="$(awk '/^MemAvailable:/ { print int($2 / 1048576) - 8 }' /proc/meminfo 2>/dev/null)"
  [ -z "$gb" ] || idle="$({ head -n 1 /proc/stat; sleep 2; head -n 1 /proc/stat; } 2>/dev/null | awk -v n="$cores" '
    { all = 0; for (i = 2; i <= 9; i++) all += $i; idle = $5 - idle; total = all - total }
    END { if (total > 0) print int(n * idle / total) - 4 }')"
  if [ -z "$idle" ]; then echo $((cores < 12 ? cores : 12)); return; fi
  dir="/sys/fs/cgroup$(sed -n 's/^0:://p' /proc/self/cgroup 2>/dev/null)"
  while [ "$dir" != /sys/fs/cgroup ] && [ "${dir#/sys/fs/cgroup/}" != "$dir" ]; do
    cap="$(cat "$dir/memory.max" 2>/dev/null)"
    case "$cap" in ''|*[!0-9]*) ;; *) cap=$((cap / 1073741824)); [ "$cap" -ge "$gb" ] || gb="$cap" ;; esac
    dir="${dir%/*}"
  done
  [ "$idle" -le "$gb" ] || idle="$gb"
  [ "$idle" -ge 4 ] || idle=4
  echo $((idle < cores ? idle : cores))
}
JOBS="${DAILY_JOBS:-$(_free_jobs)}"
OUT=""
DRY=0
ONLY=""
for arg in "$@"; do
  case "$arg" in
    --out=*) OUT="${arg#--out=}" ;;
    --dry-run) DRY=1 ;;
    --only=*) ONLY="${arg#--only=}" ;;
    -h|--help) sed -n '2,35p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "daily_full_run: unknown argument $arg (use --out=<dir>, --dry-run, --only=<steps>)" >&2; exit 2 ;;
  esac
done
[ -n "$OUT" ] || OUT="$REPO_ROOT/_lane_logs/daily-$(date -u +%Y-%m-%d)"
for step in "${STEPS[@]}"; do
  case "$(_timeout_of "$step")" in
    ''|*[!0-9]*|0) echo "daily_full_run: the $step timeout is not a positive whole number of seconds: '$(_timeout_of "$step")'" >&2; exit 2 ;;
  esac
done
case "$JOBS" in ''|*[!0-9]*|0) echo "daily_full_run: DAILY_JOBS is not a positive whole number: '$JOBS'" >&2; exit 2 ;; esac
SELECTED=("${STEPS[@]}")
if [ -n "$ONLY" ]; then
  SELECTED=()
  IFS=',' read -r -a wanted <<<"$ONLY"
  for step in "${wanted[@]}"; do
    case " ${STEPS[*]} " in
      *" $step "*) SELECTED+=("$step") ;;
      *) echo "daily_full_run: no such step '$step' (steps: ${STEPS[*]})" >&2; exit 2 ;;
    esac
  done
fi

RUNNER="${DAILY_RUNNER:-$SCRIPT_DIR/run_tests.sh}"
SUITE_RUNNER="${DAILY_RUNNER:-$SCRIPT_DIR/run_tests_bundled.sh}"
_default_python() {
  local venv="${HERMES_TEST_VENV:-$HOME/.venvs/hermes-test}" candidate
  for candidate in "$venv/Scripts/python.exe" "$venv/bin/python"; do
    [ -x "$candidate" ] && { echo "$candidate"; return; }
  done
  command -v python3 >/dev/null 2>&1 && { echo python3; return; }
  echo python
}
PY="${DAILY_PYTHON:-${HERMES_PYTHON:-$(_default_python)}}"

# The gate lists are prepush's own, so the daily run and every push run the same gates.
GATES=()
while IFS= read -r path; do [ -n "$path" ] && GATES+=("$path"); done < <(bash "$SCRIPT_DIR/prepush.sh" --list-gates)
if [ "${#GATES[@]}" -eq 0 ]; then
  echo "daily_full_run: scripts/prepush.sh named no gates (--list-gates)" >&2
  exit 2
fi

# Every pytest step times each test (row FH-DAILY-RUN-TIMES-EVERY-TEST, owner 2026-11-20): the plugin
# rides after `--`, which both runners forward to every pytest process unvalidated, and appends a
# start and an end line per test to `<out>/<step>.timings.d/<pid>.jsonl`; after the step,
# `scripts/daily_test_timings.py` folds them into `<out>/<step>.timings.json` and the summary lines.
case "$OUT" in /*|[A-Za-z]:*) ;; *) OUT="$REPO_ROOT/$OUT" ;; esac
_native() {  # a path a native Windows python can open (Git Bash's /c/... is not one)
  if command -v cygpath >/dev/null 2>&1; then cygpath -m "$1"; else printf '%s\n' "$1"; fi
}
_timed() { case "$1" in suite|gates|tooling) return 0 ;; esac; return 1; }
# The fold also writes each file's seconds into the clone's shared timing record, the one prepush's
# touched step reads when a tree has no record of its own (FH-PREPUSH-TOUCHED-NATIVE-LARGE-RECOVERY-
# OVER-BUDGET); prepush names the path, so the writer and the reader cannot drift apart.
SHARED_TIMINGS="$(bash "$SCRIPT_DIR/prepush.sh" --shared-timings-path 2>/dev/null)" || SHARED_TIMINGS=""

_command() {
  local timing=(-- -p scripts.daily_test_timings "--daily-test-timings=$(_native "$OUT/$1.timings.d")")
  case "$1" in
    suite) CMD=(bash "$SUITE_RUNNER" -j "$JOBS" --scope features --no-cache tests "${timing[@]}") ;;
    gates) CMD=(bash "$RUNNER" -j "$JOBS" "${GATES[@]}" "${timing[@]}") ;;
    doc-cite) CMD=("$PY" "$SCRIPT_DIR/doc_cite_adjacency.py" --exclude archive --exclude planned) ;;
    tooling) CMD=(bash "$RUNNER" -j "$JOBS" tests/tooling "${timing[@]}") ;;
  esac
}

# The step's timing lines into SUMMARY (a never-finished test is echoed at once too); the raw
# per-process files go once the JSON holds them.
_fold_timings() {
  local dir="$OUT/$1.timings.d" json="$OUT/$1.timings.json" line rc=0 report
  local shared=()
  [ -n "$SHARED_TIMINGS" ] && shared=(--shared-record "$(_native "$SHARED_TIMINGS")")
  report="$("$PY" "$SCRIPT_DIR/daily_test_timings.py" "$(_native "$dir")" "$(_native "$json")" \
    ${shared[@]+"${shared[@]}"})" || rc=$?
  if [ "$rc" -ne 0 ]; then
    SUMMARY+=("    timings: scripts/daily_test_timings.py failed (exit $rc); raw lines kept in $dir")
    return
  fi
  while IFS= read -r line; do
    [ -n "$line" ] || continue
    SUMMARY+=("$line")
    case "$line" in *"NEVER FINISHED"*) echo "$line" ;; esac
  done <<<"$report"
  rm -rf "$dir"
}

echo "daily_full_run — HEAD $(git rev-parse --short HEAD 2>/dev/null), logs in $OUT"
for step in "${SELECTED[@]}"; do
  _command "$step"
  echo "  step $step — timeout $(_timeout_of "$step")s — ${CMD[*]}"
done
[ "$DRY" = 1 ] && exit 0

mkdir -p "$OUT" || { echo "daily_full_run: cannot create $OUT" >&2; exit 2; }

# The managed Node and pnpm on PATH (owner ruling 2026-11-21): every runner run prepends them
# itself (scripts/_managed_node_path.sh, through scripts/_fork_test_env.sh); resolving once here
# exports the answer, so the steps reuse it instead of each starting pm's resolver, and the log
# names it ahead of every step.
# shellcheck source=scripts/_managed_node_path.sh
. "$SCRIPT_DIR/_managed_node_path.sh"
fork_managed_node_on_path "$REPO_ROOT"
if command -v timeout >/dev/null 2>&1; then
  HAVE_TIMEOUT=1
else
  HAVE_TIMEOUT=0
  echo "daily_full_run: no 'timeout' command here — the steps run without their timeouts" >&2
fi

REDS=()
SUMMARY=()
GROUPED=()
for step in "${SELECTED[@]}"; do
  _command "$step"
  log="$OUT/$step.log"
  started=$SECONDS
  echo "▶ $step (timeout $(_timeout_of "$step")s) → $log"
  {
    echo "# daily_full_run step $step — $(date -u +%Y-%m-%dT%H:%M:%SZ) — ${CMD[*]}"
    if [ "$HAVE_TIMEOUT" = 1 ]; then
      timeout --kill-after=30 "$(_timeout_of "$step")" "${CMD[@]}" </dev/null
    else
      "${CMD[@]}" </dev/null
    fi
  } >"$log" 2>&1
  rc=$?
  echo "EXIT=$rc" >>"$log"
  wall=$((SECONDS - started))
  # What a group did to a file that passes alone: a candidate for scripts/test_bundles_unbundled.txt.
  while IFS= read -r file; do
    [ -n "$file" ] && GROUPED+=("    in a group: $file")
  done < <(grep -oE '^  tests/[^ ]+\.py  # observed: .*' "$log" | sed 's/^  //')
  if [ "$rc" -eq 0 ]; then
    SUMMARY+=("✔ $step ${wall}s")
    echo "✔ $step ${wall}s"
    ! _timed "$step" || _fold_timings "$step"
    continue
  fi
  if [ "$rc" -eq 124 ] || [ "$rc" -eq 137 ]; then
    what="timed out at $(_timeout_of "$step")s"
  else
    what="red (exit $rc)"
  fi
  REDS+=("$step")
  SUMMARY+=("✘ $step $what, ${wall}s — log $log — owes a row filed today in its domain queue (fork-hygiene for a gate or the runner)")
  echo "✘ $step $what, ${wall}s"
  # The red files the runner named, each a red to file and fix today.
  while IFS= read -r file; do
    [ -n "$file" ] && SUMMARY+=("    red: $file")
  done < <(grep -oE '^(  ║ )?FAILED [^: ]+' "$log" | sed -E 's/^(  ║ )?FAILED //' | sort -u)
  ! _timed "$step" || _fold_timings "$step"
done

{
  echo "daily_full_run summary — HEAD $(git rev-parse --short HEAD 2>/dev/null) — $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  for line in "${SUMMARY[@]}" ${GROUPED[@]+"${GROUPED[@]}"}; do echo "$line"; done
  if [ "${#REDS[@]}" -eq 0 ]; then
    echo "✔ daily_full_run: green (${#SELECTED[@]} step(s))"
  else
    echo "✘ daily_full_run: RED — ${REDS[*]} — file each red as a row the same day"
  fi
} | tee "$OUT/summary.txt"
[ "${#REDS[@]}" -eq 0 ]
