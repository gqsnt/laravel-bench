#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib/env.sh"
source "$BENCH_ROOT/scripts/lib/server.sh"
bench_setup
bench_lock
trap cleanup_app EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
mkdir -p "$RESULT_DIR/verification"
receipts=()
"$BENCH_ROOT/db/reset_writes.sh"
for target in "${TARGETS[@]}"; do
    printf 'Verifying %s\n' "$target"
    start_app "$target" "$RESULT_DIR/verification/$target.log"
    receipt="$RESULT_DIR/verification/$target.json"
    taskset -c "$LOAD_CPUS" python3 "$BENCH_ROOT/scripts/lib/verify.py" "$target" "$(track_for "$target")" "$receipt"
    receipts+=("$receipt")
    stop_app
    "$BENCH_ROOT/db/reset_writes.sh"
done
jq -s --arg source_sha256 "$(bench_source_hash)" '{source_sha256: $source_sha256, stacks: .}' "${receipts[@]}" > "$RESULT_DIR/query_audit.json.tmp"
mv "$RESULT_DIR/query_audit.json.tmp" "$RESULT_DIR/query_audit.json"
printf 'Verified all %s stacks. Audit: %s\n' "${#TARGETS[@]}" "$RESULT_DIR/query_audit.json"
