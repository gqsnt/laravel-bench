#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
source ../scripts/lib/db_env.sh
bench_db_env
bench_psql -q <<'SQL'
BEGIN;
DELETE FROM chirps WHERE id > 2000000;
SELECT setval('chirps_id_seq', 2000000) \g /dev/null
COMMIT;
VACUUM ANALYZE chirps;
SELECT pg_stat_statements_reset() \g /dev/null
SQL
