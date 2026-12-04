#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
source ../../scripts/lib/db_env.sh
bench_db_env
export GOMAXPROCS=1
export APP_ENV=production APP_DEBUG=false APP_URL=http://127.0.0.1:8080
export SERVER_HOST=127.0.0.1 SERVER_PORT=8080 DB_MAX_CONNECTIONS=20 LOG_LEVEL=error
export CACHE_STORE=memory QUEUE_CONNECTION=sync
# Framework startup requires a key even though every benchmark route is stateless.
export APP_KEY="${APP_KEY:-base64:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=}"
exec bin/server serve
