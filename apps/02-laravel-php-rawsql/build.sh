#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
source ../shared/php/octane_env.sh
mkdir -p bootstrap/cache storage/framework/{cache,sessions,views} storage/logs
composer install --no-dev --no-interaction --no-progress --prefer-dist --optimize-autoloader
php artisan config:cache
php artisan route:cache
