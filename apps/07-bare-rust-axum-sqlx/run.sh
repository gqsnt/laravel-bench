#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
source ../../scripts/lib/db_env.sh
bench_db_env
export TOKIO_WORKER_THREADS=1
exec "${CARGO_TARGET_DIR:-target}/release/bare-rust-axum-sqlx"
