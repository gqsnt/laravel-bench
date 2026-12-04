#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
source ../../scripts/lib/db_env.sh
bench_db_env
export GOMAXPROCS=1
exec bin/server
