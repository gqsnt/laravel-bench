#!/usr/bin/env bash
# Sourced by the entry points after enabling Bash strict mode.
BENCH_ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
source "$BENCH_ROOT/scripts/lib/db_env.sh"
BENCH_URL=http://127.0.0.1:8080
TARGETS=(
    01-laravel-php-eloquent
    02-laravel-php-rawsql
    03-bare-swoole-pdo
    04-laravel-go-orm
    05-bare-go-pgx
    06-laravel-rust-orm
    07-bare-rust-axum-sqlx
)

bench_setup() {
    bench_db_env
    BENCH_PROFILE=${BENCH_PROFILE:-auto}
    if [[ $BENCH_PROFILE == auto ]]; then
        if (( $(nproc) >= 16 )); then BENCH_PROFILE=local; else BENCH_PROFILE=cloud; fi
    fi
    APP_CPUS=0
    case "$BENCH_PROFILE" in
        local) DB_CPUS=2-9 LOAD_CPUS=10-17 TELEMETRY_CPUS=18-19 DB_CORES=8 ;;
        cloud) DB_CPUS=1-2 LOAD_CPUS=3 TELEMETRY_CPUS=3 DB_CORES=2 ;;
        *) printf 'Invalid BENCH_PROFILE: %s\n' "$BENCH_PROFILE" >&2; return 1 ;;
    esac
    BENCH_AVAILABLE_CPUS=$(nproc)
    export BENCH_AVAILABLE_CPUS
    local cpus
    for cpus in "$APP_CPUS" "$DB_CPUS" "$LOAD_CPUS" "$TELEMETRY_CPUS"; do
        taskset -c "$cpus" true || return
    done

    BENCH_MODE=${BENCH_MODE:-standard}
    local warmup probe plateau health
    case "$BENCH_MODE" in
        fast) warmup=15 probe=15 plateau=30 health=10 ;;
        standard) warmup=30 probe=25 plateau=60 health=15 ;;
        soak) warmup=60 probe=30 plateau=120 health=20 ;;
        *) printf 'Invalid BENCH_MODE: %s\n' "$BENCH_MODE" >&2; return 1 ;;
    esac
    WARMUP_SECS=${WARMUP_SECS:-$warmup}
    PROBE_SECS=${PROBE_SECS:-$probe}
    PLATEAU_SECS=${PLATEAU_SECS:-$plateau}
    HEALTH_SECS=${HEALTH_SECS:-$health}
    RUN_ID=${RUN_ID:-$(date -u +%Y%m%dT%H%M%SZ)}
    [[ $RUN_ID =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]*$ ]] || { printf 'Invalid RUN_ID\n' >&2; return 1; }
    RESULT_DIR="$BENCH_ROOT/results/$RUN_ID"
    mkdir -p "$RESULT_DIR"
    local duration
    for duration in "$WARMUP_SECS" "$PROBE_SECS" "$PLATEAU_SECS" "$HEALTH_SECS"; do
        [[ $duration =~ ^[1-9][0-9]*$ ]] || { printf 'Durations must be positive integers\n' >&2; return 1; }
    done
    ulimit -Sn 65535 2>/dev/null || ulimit -Sn "$(ulimit -Hn)"
    export BENCH_PROFILE BENCH_MODE BENCH_URL APP_CPUS DB_CPUS DB_CORES LOAD_CPUS TELEMETRY_CPUS
    export WARMUP_SECS PROBE_SECS PLATEAU_SECS HEALTH_SECS RESULT_DIR RUN_ID
}

bench_lock() {
    exec {BENCH_LOCK_FD}>"$BENCH_ROOT/results/.benchmark.lock"
    flock -n "$BENCH_LOCK_FD" || { printf 'Another benchmark or verification is active\n' >&2; return 1; }
}

track_for() {
    case "$1" in
        01-*|04-*|06-*) printf 'B\n' ;;
        *) printf 'A\n' ;;
    esac
}

bench_source_hash() {
    (
        cd "$BENCH_ROOT"
        git ls-files -z --cached --others --exclude-standard -- apps db scripts/verify.sh scripts/lib/{db_env.sh,verify.py,server.sh,supervise.py} |
            sort -zu | xargs -0 sha256sum | sha256sum | cut -d ' ' -f1
    )
}
