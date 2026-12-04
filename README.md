# Laravel Chirps benchmark

Seven interchangeable HTTP/1.1 servers expose a health check, cursor-paginated feed, detail, and create endpoints. Track A executes the SQL in [db/sql](db/sql). Track B uses Eloquent, Laravel Go models, and Laravel Rust models with eager loading. The APIs use UTC timestamps at second precision and the runner enforces a 20-connection budget across each app. Swoole pools belong to their worker processes, so the bare server allocates 10 slots to each of two workers.

The committed [Cloud Fast report](results/cloud-fast/REPORT.md) includes the SLO brackets, latency, CPU, RSS, database saturation flags, and ablations. The results directory also includes the full SQL audit and one-second samples. When every SLO probe fails, the runner records an unavailable ceiling and uses a labeled diagnostic rate for the four plateaus. PostgreSQL can record foreign-key trigger work as nested SQL. The audit counts top-level application statements and records nested, transaction, and session-control statements.

## Ubuntu 26.04 setup

Clone the benchmark and install the OS packages. Use an x86-64 Ubuntu 26.04 host for the commands below.

```bash
git clone https://github.com/gqsnt/laravel-bench.git
cd laravel-bench

sudo apt update
sudo apt install -y build-essential pkg-config autoconf ca-certificates curl git jq unzip \
  python3 sysstat util-linux procps iproute2 nodejs npm openssl \
  postgresql-18 postgresql-client-18 libpq-dev libssl-dev libcurl4-openssl-dev \
  libc-ares-dev libzstd-dev php8.5-cli php8.5-dev php8.5-pgsql php8.5-mbstring \
  php8.5-curl php8.5-xml php8.5-zip php8.5-intl linux-tools-common linux-tools-generic

mkdir -p .tools/bin
export PATH="$PWD/.tools/bin:$PWD/.tools/go/bin:$PWD/.tools/cargo/bin:$PATH"
export CARGO_HOME="$PWD/.tools/cargo" RUSTUP_HOME="$PWD/.tools/rustup"
export FLAMEGRAPH_DIR="$PWD/.tools/FlameGraph"
export PG_BIN=/usr/lib/postgresql/18/bin

# Rust stable 1.99+ and Go 1.27.4.
curl -fsSL https://sh.rustup.rs | sh -s -- -y --profile minimal --no-modify-path
go_file=go1.27.4.linux-amd64.tar.gz
go_sha=$(curl -fsSL 'https://go.dev/dl/?mode=json&include=all' |
  jq -er --arg file "$go_file" '[.[] | .files[] | select(.filename == $file)][0].sha256')
curl -fsSL "https://go.dev/dl/$go_file" -o ".tools/$go_file"
printf '%s  %s\n' "$go_sha" ".tools/$go_file" | sha256sum -c
tar -xzf ".tools/$go_file" -C .tools

# Composer and the unified Laravel CLI.
curl -fsSL https://getcomposer.org/composer-stable.phar -o .tools/bin/composer
composer_sha=$(curl -fsSL https://getcomposer.org/composer-stable.phar.sha256sum | awk 'NR == 1 {print $1}')
printf '%s  .tools/bin/composer\n' "$composer_sha" | sha256sum -c
chmod +x .tools/bin/composer
curl -fsSL https://laravel.com/install.sh -o .tools/laravel-install.sh
LARAVEL_CLI_UNMANAGED_INSTALL="$PWD/.tools/bin" sh .tools/laravel-install.sh

# k6 and oha, with checksums from GitHub release metadata.
fetch_release() {
  local asset
  asset=$(curl -fsSL "https://api.github.com/repos/$1/releases/tags/$2" |
    jq -er --arg name "$3" '.assets[] | select(.name == $name) |
      [.browser_download_url, (.digest | sub("^sha256:"; ""))] | @tsv')
  local url sha
  read -r url sha <<< "$asset"
  curl -fsSL "$url" -o "$4"
  printf '%s  %s\n' "$sha" "$4" | sha256sum -c
}
fetch_release grafana/k6 v2.4.0 k6-v2.4.0-linux-amd64.tar.gz .tools/k6.tar.gz
tar -xzf .tools/k6.tar.gz --strip-components=1 -C .tools/bin k6-v2.4.0-linux-amd64/k6
fetch_release hatoo/oha v1.17.0 oha-linux-amd64 .tools/bin/oha
chmod +x .tools/bin/oha
git clone https://github.com/brendangregg/FlameGraph.git "$FLAMEGRAPH_DIR"

# Install Swoole with PostgreSQL coroutine support and enable CLI tracing JIT.
git clone --depth 1 --branch v6.3.0 https://github.com/swoole/swoole-src.git .tools/swoole
(
  cd .tools/swoole
  phpize8.5
  ./configure --with-php-config=/usr/bin/php-config8.5 --enable-swoole-pgsql \
    --enable-swoole-curl --enable-sockets --enable-cares --enable-zstd
  make -j"$(nproc)"
  sudo make install
)
ln -s /usr/bin/php8.5 .tools/bin/php
printf 'extension=swoole.so\nopcache.enable_cli=1\nopcache.jit=tracing\nopcache.jit_buffer_size=64M\nopcache.validate_timestamps=0\n' |
  sudo tee /etc/php/8.5/cli/conf.d/99-bench.ini >/dev/null
php -r 'foreach (["swoole","pdo_pgsql","intl"] as $x) if (!extension_loaded($x)) exit(1);
  exit(empty(opcache_get_status(false)["jit"]["on"]) || ini_get("opcache.jit") !== "tracing");'
rustc --version
go version
laravel new --help
```

## Seed PostgreSQL and run Deep Soak

These commands create a dedicated PostgreSQL cluster on TCP port 55432. Initialization drops and reloads the benchmark tables in the selected database. Use the same terminal for the exports, or re-export the paths and source the connection file when opening a new terminal.

```bash
export PGHOST=127.0.0.1 PGPORT=55432 PGUSER=bench PGDATABASE=bench
export PGSSLMODE=disable
unset DATABASE_URL
export BENCH_PGDATA="$PWD/.tools/pgdata"

if [[ ! -f .env.local ]]; then
  (umask 077; printf 'export PGPASSWORD=%s\n' "$(openssl rand -hex 24)" > .env.local)
fi
source .env.local

if [[ ! -f "$BENCH_PGDATA/PG_VERSION" ]]; then
  "$PG_BIN/initdb" -D "$BENCH_PGDATA" --username="$PGUSER" \
    --auth=scram-sha-256 --pwfile=<(printf '%s\n' "$PGPASSWORD") --locale=C.UTF-8
  cat >> "$BENCH_PGDATA/postgresql.auto.conf" <<'CONF'
listen_addresses = '127.0.0.1'
port = 55432
unix_socket_directories = '/tmp'
max_connections = 200
shared_buffers = 2GB
effective_cache_size = 6GB
work_mem = 16MB
maintenance_work_mem = 512MB
synchronous_commit = on
shared_preload_libraries = 'pg_stat_statements'
pg_stat_statements.track = all
CONF
fi

taskset -c 2-9 "$PG_BIN/pg_ctl" -D "$BENCH_PGDATA" -l "$BENCH_PGDATA/server.log" \
  -o "-c max_wal_size=4GB -c checkpoint_completion_target=0.9" -w start
psql -X -v ON_ERROR_STOP=1 -d postgres <<'SQL'
SELECT 'CREATE DATABASE bench' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'bench') \gexec
SQL
db/init_db.sh
psql -X -v ON_ERROR_STOP=1 -c 'SHOW max_wal_size; SHOW checkpoint_completion_target;'

scripts/build_all.sh
BENCH_PROFILE=local RUN_ID=local-13600k-soak scripts/verify.sh

# Keep CPU 1 idle, confirm it is CPU 0's SMT sibling, and wait for one-minute load ≤ 1.0.
cat /sys/devices/system/cpu/cpu0/topology/thread_siblings_list
uptime
perf record -e cpu-clock -F 99 -o /tmp/perf-probe -- sleep 0.1
BENCH_PROFILE=local BENCH_MODE=soak RUN_ID=local-13600k-soak scripts/run_all.sh
cat results/local-13600k-soak/REPORT.md
```

The local profile uses CPUs 0 (app), 2–9 (DB), 10–17 (load), and 18–19 (telemetry). A successful perf probe enables a separate 30-second capture at 90% of the plateau reference. Each stack’s directory contains its flamegraph SVG and top-ten symbol list. If the Ubuntu kernel denies the probe, review `kernel.perf_event_paranoid` and your host’s policy before changing it.

The local startup command applies the WAL settings to both new and existing clusters. If your benchmark cluster is already running, restart it with those options. The local runner verifies the effective settings and includes them in the report.

## Reading the ceilings

The SLO search requires read p99 ≤10 ms, write p99 ≤25 ms, zero HTTP errors and dropped iterations, and at least 100 requests in each class. Each failed rate gets a second attempt before it can lower the bracket. At the 90/10 mix, a 30-second soak probe starts at a minimum eligible rate of 34 RPS. A rate below that floor needs a longer `PROBE_SECS` to qualify.

The separate throughput search ramps until mean app CPU reaches 90% of one core on a clean probe, or it brackets a confirmed failure. A clean probe delivers the scheduled work with no dropped iterations, at most 0.1% HTTP errors, and combined p99 ≤50 ms. The report records both achieved RPS and the search stop reason. The historical Cloud Fast results use the original combined-p99 SLO.

## Other modes

`BENCH_PROFILE=auto` uses the local profile at 16 or more available CPUs. The cloud profile uses CPU 0 for the app, CPUs 1–2 for PostgreSQL, and CPU 3 for load and telemetry.

| Mode | Warmup | Health | Probe | Plateau |
|---|---:|---:|---:|---:|
| fast | 15 s | 10 s | 15 s | 30 s |
| standard | 30 s | 15 s | 25 s | 60 s |
| soak | 60 s | 20 s | 30 s | 120 s |

Duration variables override defaults. `DATABASE_URL` accepts a PostgreSQL URI and takes precedence over `PG*` connection settings. If the database role cannot read the postmaster PID file through PostgreSQL, export `PG_POSTMASTER_PID` from the cluster’s local `postmaster.pid`.

```bash
BENCH_MODE=fast RUN_ID=cloud-fast-rerun scripts/run_all.sh
```
