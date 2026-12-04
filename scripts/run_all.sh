#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib/env.sh"
source "$BENCH_ROOT/scripts/lib/server.sh"
bench_setup

if [[ $BENCH_PROFILE == local ]]; then
    read -r load _ < /proc/loadavg
    awk -v load="$load" 'BEGIN {exit !(load <= 1.0)}' ||
        { printf 'Idle-host guard: 1-minute load average is %s (> 1.0)\n' "$load" >&2; exit 1; }
    wal_settings=$(bench_psql -Atqc "SELECT current_setting('max_wal_size'), current_setting('checkpoint_completion_target'),
        pg_size_bytes(current_setting('max_wal_size')) >= pg_size_bytes('4GB')
        AND current_setting('checkpoint_completion_target')::numeric = 0.9")
    IFS='|' read -r max_wal_size checkpoint_target checkpoint_ready <<< "$wal_settings"
    printf 'PostgreSQL max_wal_size=%s checkpoint_completion_target=%s\n' "$max_wal_size" "$checkpoint_target"
    [[ $checkpoint_ready == t ]] ||
        { printf 'Apply the local PostgreSQL WAL and checkpoint settings in README.md before the benchmark\n' >&2; exit 1; }
fi

export BENCH_DB_PID=${PG_POSTMASTER_PID:-$(bench_psql -Atqc "SELECT split_part(pg_read_file('postmaster.pid'), E'\n', 1)")}
[[ $BENCH_DB_PID =~ ^[0-9]+$ && -r /proc/$BENCH_DB_PID/stat ]] ||
    { printf 'Set PG_POSTMASTER_PID to the local PostgreSQL postmaster PID\n' >&2; exit 1; }
actual_affinity=$(taskset -pc "$BENCH_DB_PID")
expected_affinity=$(taskset -c "$DB_CPUS" bash -c 'taskset -pc "$$"')
printf 'PostgreSQL %s (expected %s)\n' "$actual_affinity" "$DB_CPUS"
[[ ${actual_affinity##*: } == "${expected_affinity##*: }" ]] ||
    { printf 'Pin PostgreSQL and its workers before starting this profile\n' >&2; exit 1; }

audit="$RESULT_DIR/query_audit.json"
source_hash=$(bench_source_hash)
if ! jq -e --arg sha "$source_hash" '
    .source_sha256 == $sha and (.stacks | length == 7 and all(.http_contract == "PASS" and .sql_audit == "PASS"))
' "$audit" >/dev/null 2>&1; then
    "$BENCH_ROOT/scripts/verify.sh"
fi

bench_lock
trap cleanup_app EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
mkdir -p "$RESULT_DIR"
probe=$(mktemp)
if command -v perf >/dev/null && taskset -c "$TELEMETRY_CPUS" perf record -e cpu-clock -F 99 -o "$probe" -- sleep 0.1         >"$RESULT_DIR/perf-probe.log" 2>&1; then
    BENCH_PERF=enabled
    FLAMEGRAPH_DIR=${FLAMEGRAPH_DIR:-$BENCH_ROOT/.tools/FlameGraph}
    [[ -x $FLAMEGRAPH_DIR/stackcollapse-perf.pl && -x $FLAMEGRAPH_DIR/flamegraph.pl ]] ||
        { printf 'Set FLAMEGRAPH_DIR to the FlameGraph checkout before profiling\n' >&2; rm -f "$probe"; exit 1; }
    export FLAMEGRAPH_DIR
elif [[ $BENCH_PROFILE == cloud ]] && grep -Eqi 'operation not permitted|permission|paranoid' "$RESULT_DIR/perf-probe.log"; then
    BENCH_PERF='skipped (EPERM in cloud sandbox)'
elif ! command -v perf >/dev/null; then
    BENCH_PERF='skipped (perf unavailable)'
    printf '%s\n' "$BENCH_PERF" > "$RESULT_DIR/perf-probe.log"
else
    BENCH_PERF='skipped (perf probe failed)'
fi
rm -f "$probe"
export BENCH_PERF
taskset -c "$TELEMETRY_CPUS" python3 "$BENCH_ROOT/scripts/lib/environment.py"
"$BENCH_ROOT/db/reset_writes.sh"

for target in "${TARGETS[@]}"; do
    printf '\nBenchmarking %s\n' "$target"
    target_dir="$RESULT_DIR/$target"
    mkdir -p "$target_dir"
    start_app "$target" "$target_dir/server.log"
    taskset -c "$TELEMETRY_CPUS" python3 "$BENCH_ROOT/scripts/lib/run_target.py"         "$target" "$APP_SERVER_PID" "$BENCH_DB_PID" "$target_dir"
    stop_app
    "$BENCH_ROOT/db/reset_writes.sh"
    sleep 5
done

python3 "$BENCH_ROOT/scripts/report.py" "$RESULT_DIR"
printf 'Report: %s\n' "$RESULT_DIR/REPORT.md"
