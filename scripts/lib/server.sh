#!/usr/bin/env bash
APP_PID=
APP_SERVER_PID=
APP_PID_FILE=

port_is_free() {
    [[ -z $(ss -H -ltn 'sport = :8080') ]]
}

start_app() {
    local target=$1 log=$2
    port_is_free || { printf 'Port 8080 already has a listener\n' >&2; return 1; }
    APP_PID_FILE="${log%.log}.pid"
    rm -f "$APP_PID_FILE"
    # Close the lock in the child so the lock cannot outlive this runner.
    (
        exec {BENCH_LOCK_FD}>&-
        exec setsid taskset -c "$APP_CPUS" python3 "$BENCH_ROOT/scripts/lib/supervise.py" \
            "$APP_PID_FILE" "$BENCH_ROOT/apps/$target/run.sh"
    ) >"$log" 2>&1 &
    APP_PID=$!
    for ((attempt=0; attempt<150; attempt++)); do
        if ! kill -0 "$APP_PID" 2>/dev/null; then break; fi
        if curl -fsS --noproxy '*' --max-time 1 "$BENCH_URL/health" 2>/dev/null | jq -e '. == {"ok":true}' >/dev/null; then
            read -r APP_SERVER_PID < "$APP_PID_FILE"
            return
        fi
        sleep 0.2
    done
    printf '%s failed to become healthy. See %s\n' "$target" "$log" >&2
    return 1
}

app_processes() {
    ps -eo pid=,sid= | awk -v session="$APP_PID" '$2 == session {print $1}'
}

stop_app() {
    [[ -n $APP_PID ]] || return 0
    # Foreground frameworks can forward SIGTERM to their own worker managers.
    kill -TERM "$APP_PID" 2>/dev/null || true
    local attempt
    for ((attempt=0; attempt<60; attempt++)); do
        if ! kill -0 "$APP_PID" 2>/dev/null; then
            wait "$APP_PID" 2>/dev/null || true
        fi
        if [[ -z $(app_processes) ]] && port_is_free; then
            rm -f "$APP_PID_FILE"
            APP_PID=
            return 0
        fi
        sleep 0.2
    done
    printf 'Server process group %s did not exit cleanly\n' "$APP_PID" >&2
    kill -TERM -- "-$APP_PID" 2>/dev/null || true
    for ((attempt=0; attempt<20; attempt++)); do
        if [[ -z $(app_processes) ]] && port_is_free; then break; fi
        sleep 0.2
    done
    if [[ -n $(app_processes) ]]; then kill -KILL -- "-$APP_PID" 2>/dev/null || true; fi
    wait "$APP_PID" 2>/dev/null || true
    APP_PID=
    return 1
}

cleanup_app() {
    local status=$?
    trap - EXIT
    if [[ -n $APP_PID ]]; then
        stop_app || true
        "$BENCH_ROOT/db/reset_writes.sh" || true
    fi
    exit "$status"
}
