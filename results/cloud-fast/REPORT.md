# Seven-stack web benchmark · cloud-fast

## Environment and validity

- **Host** — INTEL(R) XEON(R) PLATINUM 8573C, Debian GNU/Linux 13 (trixie), Linux 6.18.64, 5 available logical CPUs, cgroup CPU quota 4 CPU-equivalent (400,000 µs per 100,000 µs), cgroup memory limit 16 GiB, KVM virtual machine.
- **Affinity** — app CPU 0, PostgreSQL actual CPU 1,2, loadgen CPU 3, telemetry CPU 3. PostgreSQL process affinities were 1,2.
- **Mode** — fast on the cloud profile. Warmup 15 s, health 10 s, probes 15 s, four 30 s plateaus. HTTP/1.1 keep-alive, file limit 16,384.
- **PostgreSQL** — PostgreSQL 18.7 (Debian 18.7-1.pgdg13+5) on x86_64-pc-linux-gnu, compiled by gcc (Debian 14.2.0-19) 14.2.0, 64-bit. shared_buffers=2GB, fsync=on, synchronous_commit=on, pg_stat_statements.track=all.
- **App toolchain** — PHP 8.5.13 (cli) (built: Nov 20 2026 15:00:54) (NTS), go version go1.27.4 linux/amd64, rustc 1.100.1 (20ddd0171 2026-11-25), cargo 1.100.1 (3acc79c0c 2026-11-05), Laravel CLI 0.4.2, Node v24.22.3, Composer version 2.11.3 2026-11-24 10:14:18. swoole 6.3.0, pdo_pgsql 8.5.13, intl 8.5.13, tracing JIT enabled.
- **Frameworks and drivers** — laravel/framework v13.45.0, laravel/octane v2.26.0, github.com/jackc/pgx/v5 v5.12.0, go.laravel.com v0.2.0, axum 0.8.9, laravel-rust 0.2.0, sqlx 0.9.1.
- **Load and telemetry tools** — k6 v2.4.0 (commit/dd9395906d, go1.26.11, linux/amd64), oha 1.17.0, sysstat version 12.7.5, taskset from util-linux 2.41.5, jq-1.7.
- **HTTP and SQL audit** — all seven stacks passed. Track A recorded exactly 1.00 top-level SQL calls/request for each route variant. All seven health endpoints issued zero SQL. The audit includes connection controls, transactions, and PostgreSQL’s nested foreign-key statements.
- **Profiling** — skipped (EPERM in cloud sandbox).
- **Environment recovery** — The baked startup script and system installation were absent. The tools and PostgreSQL 18 cluster were recovered in user-owned workspace paths. PostgreSQL passed the non-root cold restart and affinity check.
- **Guest scheduling** — from 03:20:49 +0100 through 03:44:37 +0100, guest CPU steal time was cpu0 3.6%, cpu1 1.8%, cpu2 2.1%, cpu3 5.3%. The cgroup recorded 0 additional quota throttles.
- **Cloud validity** — the load generator and telemetry share one CPU. Virtualization, host scheduling, and the two-core PostgreSQL allocation can limit observed throughput. Short probes and low request counts make the cloud ceiling estimates sensitive to scheduling noise. The DB flag triggers above 75% of its allocation in any plateau sample.
- Reported ceilings are the highest passing probes. The next failing rates bound the estimate. The search stops within 5% or 10 RPS, whichever is larger. Each passing probe had zero errors, zero drops, and p99 ≤10 ms.

## Seven-stack results

Latency columns are p50/p95/p99 in ms. CPU percentages use one logical CPU as 100%. CPU and steady/peak RSS in the master table are from the 90% plateau. Health RPS counts completed HTTP 200 responses.

| # | Stack | Track | SQL/req feed/cursor/detail/create | Health RPS | SLO ceiling RPS | 50% latency | 90% latency | RSS MiB steady/peak | App CPU | DB CPU |
|---:|---|:---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | Laravel PHP / Eloquent | B | 2.00/2.00/2.00/2.00 | 910 | **3** | 5.86/9.91/16.55 | 6.08/16.99/24.64 | 244.7/244.7 | 2.3% | 0.5% |
| 2 | Laravel PHP / raw SQL | A | 1.00/1.00/1.00/1.00 | 932 | **54** | 2.56/4.11/10.50 | 2.39/4.85/9.16 | 202.8/202.8 | 8.6% | 3.4% |
| 3 | Bare Swoole / PDO | A | 1.00/1.00/1.00/1.00 | 111,042 | **187** | 1.34/2.66/6.10 | 1.27/3.01/6.03 | 76.1/76.1 | 6.1% | 13.0% |
| 4 | Laravel Go / ORM | B | 2.00/2.00/2.00/2.00 | 19,865 | **226** | 0.99/3.88/9.37 | 0.97/3.19/7.71 | 37.3/37.3 | 14.6% | 6.9% |
| 5 | Bare Go / pgx | A | 1.00/1.00/1.00/1.00 | 60,122 | **242** | 0.80/1.61/4.28 | 0.77/1.58/3.96 | 21.0/21.0 | 4.5% | 9.9% |
| 6 | Laravel Rust / ORM | B | 2.00/2.00/2.00/2.00 | 73,037 | **210** | 0.87/3.02/5.40 | 0.76/2.82/7.64 | 32.8/33.2 | 7.2% | 6.0% |
| 7 | Bare Rust / Axum + SQLx | A | 1.00/1.00/1.00/1.00 | 101,338 | **7** | 1.68/4.31/12.22 | 1.58/4.39/9.11 | 5.6/5.6 | 0.3% | 1.0% |

### Plateau and database audit

| # | Passing probe p99 ms / requests | Next failing probe RPS | Plateau reference RPS | Plateau RPS 25/50/75/90% | SLO plateaus passed | Plateau drops | Worst plateau errors | DB allocation at 90% avg/peak | Max DB allocation across plateaus | 90% app SQL QPS | Max app connections | DB validity |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| 1 | 9.15 / 46 | 6 | 3 | 1/1/2/2 | 1/4 | 0/0/0/0 | 0.000% | 0.2%/1.0% | 3.9% | 4 | 2 | PASS |
| 2 | 8.67 / 811 | 62 | 54 | 13/27/40/48 | 1/4 | 0/0/0/0 | 0.000% | 1.7%/3.0% | 11.6% | 48 | 2 | PASS |
| 3 | 9.32 / 2,806 | 194 | 187 | 46/93/140/168 | 3/4 | 0/0/0/0 | 0.000% | 6.5%/10.0% | 44.0% | 167 | 20 | PASS |
| 4 | 5.17 / 3,391 | 234 | 226 | 56/113/169/203 | 3/4 | 0/0/0/0 | 0.000% | 3.5%/6.4% | 8.0% | 404 | 20 | PASS |
| 5 | 4.33 / 3,631 | 250 | 242 | 60/121/181/217 | 3/4 | 0/0/0/0 | 0.000% | 4.9%/7.5% | 7.5% | 216 | 20 | PASS |
| 6 | 4.37 / 3,151 | 218 | 210 | 52/105/157/189 | 4/4 | 0/0/0/0 | 0.000% | 3.0%/5.6% | 7.5% | 376 | 20 | PASS |
| 7 | 6.54 / 106 | 15 | 7 | 1/3/5/6 | 2/4 | 0/0/0/0 | 0.000% | 0.5%/2.0% | 2.0% | 6 | 20 | PASS |

Bare Rust achieved 500.0 RPS at the 500 RPS probe with p50 0.85 ms and p99 17.81 ms. The 10 ms p99 requirement accounts for its low passing ceiling.

Plateau rates round down to whole RPS with a minimum of 1 RPS. A passing 15-second probe can be followed by a plateau with p99 above 10 ms.

Warmups recorded 36 dropped iterations and failing search probes recorded 197. Per-probe and plateau JSON includes achieved RPS, p99.9, errors, and drops. One-second plateau samples include process-tree CPU and RSS, SQL calls, and database transactions. Summed RSS counts shared pages for each process that maps them.

## Ablation deltas

- **Eloquent tax (#1 vs #2)** — 3 vs 54 ceiling RPS (-51 RPS, -94.4% relative to the second stack). p99 at each stack’s 90% plateau was 24.64 vs 9.16 ms.
- **Laravel PHP framework tax (#2 vs #3)** — 54 vs 187 ceiling RPS (-133 RPS, -71.1% relative to the second stack). p99 at each stack’s 90% plateau was 9.16 vs 6.03 ms.
- **Laravel Go framework + ORM tax (#4 vs #5)** — 226 vs 242 ceiling RPS (-16 RPS, -6.6% relative to the second stack). p99 at each stack’s 90% plateau was 7.71 vs 3.96 ms.
- **Laravel Rust framework + ORM tax (#6 vs #7)** — 210 vs 7 ceiling RPS (+203 RPS, +2900.0% relative to the second stack). p99 at each stack’s 90% plateau was 7.64 vs 9.11 ms.
- **Raw SQL runtime parity (#3 vs #5 vs #7)** — #3 187 RPS (+0.0% vs first), #5 242 RPS (+29.4% vs first), #7 7 RPS (-96.3% vs first).
- **Idiomatic framework parity (#1 vs #4 vs #6)** — #1 3 RPS (+0.0% vs first), #4 226 RPS (+7433.3% vs first), #6 210 RPS (+6900.0% vs first).

The ablations compare complete stack configurations. Worker models, transport libraries, driver behavior, and headroom on the VM contribute to the observed deltas.
