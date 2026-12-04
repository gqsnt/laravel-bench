#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
source ../shared/php/octane_env.sh
# Refresh the cached connection if the runtime environment changed after build.
php artisan config:cache
exec php artisan octane:start --server=swoole --host=127.0.0.1 --port=8080 --workers=2 --max-requests=10000 --no-interaction
