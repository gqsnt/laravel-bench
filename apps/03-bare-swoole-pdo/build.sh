#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
php -l ../shared/php/Contract.php
php -l server.php
php -r 'exit(!class_exists("Swoole\\Database\\PDOPool") || !extension_loaded("pdo_pgsql"));'
