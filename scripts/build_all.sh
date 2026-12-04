#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/lib/env.sh"
for target in "${TARGETS[@]}"; do
    printf '\nBuilding %s\n' "$target"
    "$BENCH_ROOT/apps/$target/build.sh"
done
