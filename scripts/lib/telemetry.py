"""Sample Linux process trees and PostgreSQL counters at plateau boundaries."""

import json
import os
import statistics
import subprocess
import time
from pathlib import Path

CLK_TCK = os.sysconf("SC_CLK_TCK")
PAGE_SIZE = os.sysconf("SC_PAGE_SIZE")
PG_STATS = r"""SELECT json_build_object(
    'tx', (SELECT xact_commit + xact_rollback FROM pg_stat_database
        WHERE datname=current_database()),
    'connections', (SELECT count(*) FROM pg_stat_activity
        WHERE datname=current_database() AND usename=current_user
            AND backend_type = 'client backend' AND pid <> pg_backend_pid()),
    'top', coalesce(sum(calls) FILTER (WHERE toplevel), 0),
    'nested', coalesce(sum(calls) FILTER (WHERE NOT toplevel), 0))
FROM pg_stat_statements
WHERE dbid = (SELECT oid FROM pg_database WHERE datname=current_database())
  AND userid = (SELECT oid FROM pg_roles WHERE rolname=current_user)
  AND query ~* '^(SELECT|INSERT|WITH|UPDATE|DELETE)\y'
  AND query ~* '\y(chirps|authors)\y'
  AND query NOT ILIKE '%pg_stat_%';"""


def process_snapshot():
    processes = {}
    for entry in Path("/proc").iterdir():
        if not entry.name.isdecimal():
            continue
        try:
            values = (entry / "stat").read_text().rsplit(")", 1)[1].split()
            if values[0] != "Z":
                processes[int(entry.name)] = {
                    "parent": int(values[1]),
                    "group": int(values[2]),
                    "ticks": int(values[11]) + int(values[12]),
                    "start": int(values[19]),
                    "rss": int(values[21]),
                }
        except (OSError, ValueError, IndexError):
            continue
    return processes


def descendants(processes, root, group=None):
    selected = {root}
    if group is not None:
        selected.update(pid for pid, proc in processes.items() if proc["group"] == group)
    while True:
        children = {pid for pid, proc in processes.items() if proc["parent"] in selected}
        if children <= selected:
            return {pid: processes[pid] for pid in selected if pid in processes}
        selected.update(children)


def cpu_delta(before, after, before_uptime):
    ticks = 0
    for pid, proc in after.items():
        previous = before.get(pid)
        if previous is not None and previous["start"] == proc["start"]:
            ticks += max(0, proc["ticks"] - previous["ticks"])
        elif proc["start"] >= before_uptime * CLK_TCK:
            ticks += proc["ticks"]
    return ticks / CLK_TCK


def snapshot(app_pid, db_pid, stats):
    processes = process_snapshot()
    return {
        "time": time.monotonic(),
        "uptime": float(Path("/proc/uptime").read_text().split()[0]),
        "app": descendants(processes, app_pid, app_pid),
        "db": descendants(processes, db_pid),
        "stats": stats,
    }


class Sampler:
    def __init__(self, app_pid, db_pid):
        self.app_pid = app_pid
        self.db_pid = db_pid
        self.client = subprocess.Popen(
            ["psql", "-X", "-w", "-qAt", "-v", "ON_ERROR_STOP=1"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
            env={**os.environ, "PGAPPNAME": "bench-telemetry"},
        )
        self.samples = []
        self.previous = self.read()
        self.start = self.previous["time"]

    def read(self):
        self.client.stdin.write(PG_STATS.replace("\n", " ") + "\n")
        self.client.stdin.flush()
        counters = json.loads(self.client.stdout.readline())
        return snapshot(self.app_pid, self.db_pid, counters)

    def sample(self):
        current = self.read()
        previous = self.previous
        elapsed = current["time"] - previous["time"]
        if elapsed < 0.12:
            return
        stats = current["stats"]
        old_stats = previous["stats"]
        self.samples.append({
            "elapsed_seconds": round(current["time"] - self.start, 3),
            "interval_seconds": round(elapsed, 3),
            "app_cpu_pct": round(100 * cpu_delta(previous["app"], current["app"], previous["uptime"]) / elapsed, 2),
            "app_rss_mib": round(sum(p["rss"] for p in current["app"].values()) * PAGE_SIZE / 2**20, 2),
            "db_cpu_pct": round(100 * cpu_delta(previous["db"], current["db"], previous["uptime"]) / elapsed, 2),
            "db_connections": stats["connections"],
            "db_query_delta": stats["top"] - old_stats["top"],
            "db_nested_query_delta": stats["nested"] - old_stats["nested"],
            "db_transaction_delta": stats["tx"] - old_stats["tx"],
        })
        self.previous = current

    def close(self):
        self.client.stdin.close()
        if self.client.wait(timeout=5) != 0:
            raise RuntimeError("PostgreSQL sampling failed")

    def summary(self):
        samples = self.samples
        if not samples:
            raise RuntimeError("No telemetry samples were collected")
        elapsed = sum(sample["interval_seconds"] for sample in samples)

        def weighted(field):
            return sum(sample[field] * sample["interval_seconds"] for sample in samples) / elapsed

        def peak(field):
            return max(sample[field] for sample in samples)

        db_avg = weighted("db_cpu_pct")
        db_peak = peak("db_cpu_pct")
        capacity = 100 * int(os.environ["DB_CORES"])
        cloud = os.environ["BENCH_PROFILE"] == "cloud"
        if cloud:
            validity = "CLOUD_DB_LIMITED" if db_peak > 0.75 * capacity else "PASS"
        else:
            validity = "PASS" if db_peak < 0.50 * capacity else "LOCAL_DB_LIMITED"

        return {
            "app_cpu_pct": round(weighted("app_cpu_pct"), 2),
            "app_steady_rss_mib": round(statistics.median(sample["app_rss_mib"] for sample in samples), 2),
            "app_peak_rss_mib": peak("app_rss_mib"),
            "db_cpu_pct": round(db_avg, 2),
            "db_peak_cpu_pct": db_peak,
            "db_pct_allocated": round(100 * db_avg / capacity, 2),
            "db_peak_pct_allocated": round(100 * db_peak / capacity, 2),
            "db_peak_connections": peak("db_connections"),
            "db_qps": round(sum(sample["db_query_delta"] for sample in samples) / elapsed, 2),
            "db_nested_qps": round(sum(sample["db_nested_query_delta"] for sample in samples) / elapsed, 2),
            "db_tps": round(sum(sample["db_transaction_delta"] for sample in samples) / elapsed, 2),
            "db_validity": validity,
            "samples": samples,
        }
