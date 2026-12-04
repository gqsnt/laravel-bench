#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
source ../scripts/lib/db_env.sh
bench_db_env
bench_psql -c 'CREATE EXTENSION IF NOT EXISTS pg_stat_statements'
bench_psql --single-transaction -f schema.sql -f seed.sql
bench_psql -c 'VACUUM ANALYZE'
bench_psql -c 'SELECT pg_stat_statements_reset()'
