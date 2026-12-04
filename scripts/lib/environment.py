"""Record benchmark inputs without connection credentials."""

import datetime
import json
import os
import platform
import resource
import subprocess
import tomllib
from pathlib import Path

from search import (
    APP_CPU_TARGET_PCT, CLEAN_ERROR_RATE, CLEAN_P99_MS, MIN_REQUESTS_PER_KIND, READ_P99_MS, WRITE_P99_MS,
)
from telemetry import descendants, process_snapshot

ROOT = Path(__file__).resolve().parents[2]


def output(*args):
    return subprocess.check_output(args, text=True, stderr=subprocess.STDOUT).strip()


def versions():
    commands = {
        "rustc": ("rustc", "--version"),
        "cargo": ("cargo", "--version"),
        "go": ("go", "version"),
        "php": ("php", "-v"),
        "php_extensions": (
            "php", "-r",
            'foreach (["swoole","pdo_pgsql","intl"] as $x) echo $x," ",phpversion($x),PHP_EOL;'
            ' echo "JIT ",ini_get("opcache.jit")," ",json_encode(opcache_get_status(false)["jit"]),PHP_EOL;',
        ),
        "composer": ("composer", "--version"),
        "node": ("node", "-v"),
        "laravel_cli": ("laravel", "--version"),
        "psql": ("psql", "--version"),
        "k6": ("k6", "version"),
        "oha": ("oha", "--version"),
        "pidstat": ("pidstat", "-V"),
        "taskset": ("taskset", "--version"),
        "jq": ("jq", "--version"),
    }
    return {name: output(*command).splitlines()[0] if name != "php_extensions" else output(*command)
            for name, command in commands.items()}



def dependencies():
    root = ROOT / "apps"
    php = json.loads((root / "01-laravel-php-eloquent/composer.lock").read_text())["packages"]
    go = (root / "go.mod").read_text().splitlines()
    rust = []
    for app in ("06-laravel-rust-orm", "07-bare-rust-axum-sqlx"):
        rust.extend(tomllib.loads((root / app / "Cargo.lock").read_text())["package"])
    wanted = {"laravel/framework", "laravel/octane", "go.laravel.com", "github.com/jackc/pgx/v5",
              "laravel-rust", "axum", "sqlx"}
    result = {pkg["name"]: pkg["version"] for pkg in php if pkg["name"] in wanted}
    for line in go:
        fields = line.split()
        if len(fields) >= 2 and fields[0] in wanted:
            result[fields[0]] = fields[1]
    result.update({pkg["name"]: pkg["version"] for pkg in rust if pkg["name"] in wanted and "source" in pkg})
    return result


def affinity():
    root = int(os.environ["BENCH_DB_PID"])
    processes = descendants(process_snapshot(), root)
    return {
        str(pid): output("taskset", "-pc", str(pid)).rsplit(": ", 1)[-1]
        for pid in sorted(processes)
    }


def db_settings():
    sql = """SELECT json_build_object(
        'server_version', version(), 'shared_buffers', current_setting('shared_buffers'),
        'effective_cache_size', current_setting('effective_cache_size'),
        'work_mem', current_setting('work_mem'), 'synchronous_commit', current_setting('synchronous_commit'),
        'track', current_setting('pg_stat_statements.track'), 'max_connections', current_setting('max_connections'),
        'fsync', current_setting('fsync'), 'timezone', current_setting('TimeZone'),
        'max_wal_size', current_setting('max_wal_size'),
        'checkpoint_completion_target', current_setting('checkpoint_completion_target'));"""
    return json.loads(output("psql", "-X", "-w", "-qAt", "-v", "ON_ERROR_STOP=1", "-c", sql))


def optional_file(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None


def main():
    report = {
        "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "run_id": os.environ["RUN_ID"],
        "profile": os.environ["BENCH_PROFILE"],
        "mode": os.environ["BENCH_MODE"],
        "durations": {name: int(os.environ[name]) for name in
                      ("WARMUP_SECS", "HEALTH_SECS", "PROBE_SECS", "PLATEAU_SECS")},
        "slo": {
            "read_p99_ms": READ_P99_MS,
            "write_p99_ms": WRITE_P99_MS,
            "min_requests_per_kind": MIN_REQUESTS_PER_KIND,
        },
        "throughput_policy": {
            "app_cpu_target_pct": APP_CPU_TARGET_PCT,
            "p99_ms": CLEAN_P99_MS,
            "max_error_rate": CLEAN_ERROR_RATE,
        },
        "cpu_model": next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                          if line.startswith("model name")),
        "available_cpus": int(os.environ["BENCH_AVAILABLE_CPUS"]),
        "cpu_quota": optional_file("/sys/fs/cgroup/cpu.max"),
        "cgroup_memory_limit": optional_file("/sys/fs/cgroup/memory.max"),
        "virtualization": dict(line.split(":", 1) for line in output("lscpu").splitlines() if ":" in line).get("Hypervisor vendor", "").strip(),
        "kernel": platform.release(),
        "os": platform.freedesktop_os_release()["PRETTY_NAME"],
        "load_average_1m": os.getloadavg()[0],
        "fd_limit": resource.getrlimit(resource.RLIMIT_NOFILE),
        "app_cpus": os.environ["APP_CPUS"],
        "db_expected_cpus": os.environ["DB_CPUS"],
        "db_affinity": affinity(),
        "db_postmaster_pid": int(os.environ["BENCH_DB_PID"]),
        "load_cpus": os.environ["LOAD_CPUS"],
        "telemetry_cpus": os.environ["TELEMETRY_CPUS"],
        "versions": versions(),
        "dependencies": dependencies(),
        "postgres": db_settings(),
        "perf": os.environ["BENCH_PERF"],
        "perf_probe": optional_file(Path(os.environ["RESULT_DIR"]) / "perf-probe.log"),
        "environment_note": os.environ.get("BENCH_ENV_NOTE", ""),
    }
    Path(os.environ["RESULT_DIR"], "environment.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
