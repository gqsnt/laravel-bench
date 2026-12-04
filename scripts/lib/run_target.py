#!/usr/bin/env python3
"""Measure a single target with an open-loop, bounded SLO search."""
import json
import math
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from search import (
    MIN_REQUESTS_PER_KIND, READ_P99_MS, WRITE_P99_MS,
    clean_passed, cpu_saturated, sample_sufficient, search_ceiling, slo_passed,
)
from telemetry import Sampler, descendants, process_snapshot

ROOT = Path(__file__).resolve().parents[2]
URL = os.environ["BENCH_URL"]
LOAD_CPUS = os.environ["LOAD_CPUS"]
TELEMETRY_CPUS = os.environ["TELEMETRY_CPUS"]
PERF_STATE = os.environ["BENCH_PERF"]
DEFAULT_SEED = 20260101


def save(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
    temporary.replace(path)


class Benchmark:
    def __init__(self, target, app_pid, db_pid, output):
        self.target = target
        self.app_pid = app_pid
        self.db_pid = db_pid
        self.output = output
        self.output.mkdir(parents=True, exist_ok=True)
        self.warm_rate = 100 if target.startswith("01-") else 500
        self.vus_threads = str(len(os.sched_getaffinity(0) if LOAD_CPUS == TELEMETRY_CPUS else cpu_set(LOAD_CPUS)))
        self.probe_seconds = int(os.environ["PROBE_SECS"])
        # One write is scheduled in each block of ten requests.
        self.min_probe_rate = math.ceil(10 * MIN_REQUESTS_PER_KIND / self.probe_seconds)
        self.max_probe_rate = int(os.environ.get("SLO_MAX_RPS", "32000"))
        if self.max_probe_rate < 1:
            raise ValueError("SLO_MAX_RPS must be positive")
        self.probes = []
        self.throughput_probes = []

    def workload(self, label, rate, duration, telemetry=False):
        result = self.output / f"{label}.json"
        result.unlink(missing_ok=True)
        command = [
            "taskset", "-c", LOAD_CPUS, "k6", "run", "--quiet", "--no-color",
            "--new-machine-readable-summary=false", str(ROOT / "bench/workload.js"),
        ]
        env = {
            **os.environ,
            "GOMAXPROCS": self.vus_threads,
            "K6_NO_USAGE_REPORT": "true",
            "NO_PROXY": "127.0.0.1,localhost",
            "no_proxy": "127.0.0.1,localhost",
            "BENCH_RATE": str(rate),
            "BENCH_DURATION": str(duration),
            "BENCH_READ_P99_MS": str(READ_P99_MS),
            "BENCH_WRITE_P99_MS": str(WRITE_P99_MS),
            "BENCH_SEED": str(DEFAULT_SEED),
            "BENCH_SUMMARY": str(result),
        }
        sampler = Sampler(self.app_pid, self.db_pid) if telemetry else None
        try:
            with (self.output / f"{label}.log").open("w") as log:
                with subprocess.Popen(command, env=env, stdout=log, stderr=subprocess.STDOUT) as process:
                    deadline = time.monotonic()
                    while sampler and process.poll() is None:
                        deadline += 1
                        try:
                            process.wait(timeout=max(0.001, deadline - time.monotonic()))
                        except subprocess.TimeoutExpired:
                            sampler.sample()
                    code = process.wait()
                    if sampler:
                        sampler.sample()
        finally:
            if sampler:
                sampler.close()
        # k6 writes its summary when a latency threshold fails (exit 99).
        if code not in (0, 99) or not result.is_file():
            raise RuntimeError(f"k6 failed for {self.target}/{label}; inspect {label}.log")
        stats = json.loads(result.read_text())
        stats["sample_sufficient"] = sample_sufficient(stats)
        stats["slo_pass"] = slo_passed(stats)
        if sampler:
            stats["telemetry"] = sampler.summary()
            if stats["telemetry"]["db_peak_connections"] > 20:
                raise RuntimeError(f"{self.target} exceeded the database connection cap")
        save(result, stats)
        print(
            f"{self.target} {label}: {rate} offered, {stats['achieved_rps']:.1f} achieved, "
            f"read/write p99 {stats['read_p99_ms']}/{stats['write_p99_ms']} ms, "
            f"{stats['error_rate']:.3%} errors, "
            f"{stats['dropped_iterations']} dropped ({'PASS' if stats['slo_pass'] else 'FAIL'})",
            flush=True,
        )
        return stats

    def health(self):
        health = self.output / "health.json"
        with health.open("w") as out, (self.output / "health.log").open("w") as log:
            subprocess.run(
                ["taskset", "-c", LOAD_CPUS, "oha", "-z", os.environ["HEALTH_SECS"] + "s",
                 "-c", "64", "--no-tui", "--output-format", "json", URL + "/health"],
                check=True, stdout=out, stderr=log,
            )
        data = json.loads(health.read_text())
        status_counts = data["statusCodeDistribution"]
        errors = {name: count for name, count in data.get("errorDistribution", {}).items()
                  if name != "aborted due to deadline"}
        if not status_counts.get("200"):
            raise RuntimeError(f"No successful health responses for {self.target}: {status_counts}, {errors}")
        if errors or set(status_counts) != {"200"}:
            print(f"{self.target} health errors: {status_counts}, {errors}", flush=True)
        return status_counts["200"] / data["summary"]["total"], errors

    def probe(self, rate, throughput=False):
        records = self.throughput_probes if throughput else self.probes
        prefix = "throughput-probe" if throughput else "probe"
        for attempt in (1, 2):
            measurement = self.workload(
                f"{prefix}-{len(records) + 1:02d}-{rate}", rate, self.probe_seconds, telemetry=throughput,
            )
            accepted = clean_passed(measurement) if throughput else measurement["slo_pass"]
            measurement.update(attempt=attempt, probe_pass=accepted)
            records.append(measurement)
            save(self.output / f"{prefix}s.json", records)
            print(f"{self.target} {prefix} {rate} attempt {attempt}: {'accepted' if accepted else 'failed'}",
                  flush=True)
            if accepted:
                return measurement
        return None

    def profile(self, rate):
        if PERF_STATE != "enabled":
            return PERF_STATE
        directory = Path(os.environ["FLAMEGRAPH_DIR"])
        data = self.output / "app.perf.data"
        pids = sorted(descendants(process_snapshot(), self.app_pid, self.app_pid))
        with (self.output / "perf-record.log").open("w") as log:
            recording = subprocess.Popen(
                ["taskset", "-c", TELEMETRY_CPUS, "perf", "record", "-e", "cpu-clock", "-F", "999",
                 "-g", "--call-graph", "dwarf,8192", "-p", ",".join(map(str, pids)),
                 "-o", str(data)],
                stdout=log, stderr=log,
            )
            try:
                self.workload("profile", rate, 30)
            finally:
                if recording.poll() is None:
                    recording.send_signal(signal.SIGINT)
                recording.wait(timeout=15)
        if recording.returncode or not data.is_file():
            raise RuntimeError(f"perf record failed for {self.target}")
        with (self.output / "flamegraph.svg").open("w") as graph:
            with subprocess.Popen(["perf", "script", "-i", str(data)], stdout=subprocess.PIPE) as script:
                with subprocess.Popen([str(directory / "stackcollapse-perf.pl")], stdin=script.stdout, stdout=subprocess.PIPE) as folded:
                    script.stdout.close()
                    subprocess.run([str(directory / "flamegraph.pl")], stdin=folded.stdout, stdout=graph, check=True)
                    folded.stdout.close()
                    if folded.wait() or script.wait():
                        raise RuntimeError("Could not fold perf stacks")

        report = subprocess.check_output(
            ["perf", "report", "--stdio", "--no-children", "--percent-limit", "0", "-i", str(data)], text=True,
        )
        symbols = [line.strip() for line in report.splitlines() if "%" in line and not line.startswith("#")]
        (self.output / "perf-top-10.txt").write_text("\n".join(symbols[:10]) + "\n")
        return {"status": "captured", "flamegraph": "flamegraph.svg", "top_10": "perf-top-10.txt"}

    def run(self):
        warmup = self.workload("warmup", self.warm_rate, int(os.environ["WARMUP_SECS"]))
        floor, health_errors = self.health()
        ceiling_probe, first_failure, ceiling_status = search_ceiling(
            self.probe, self.warm_rate, self.min_probe_rate, self.max_probe_rate,
        )
        ceiling = ceiling_probe["offered_rps"] if ceiling_probe else None
        reference = ceiling
        if reference is None:
            clean = [probe for probe in self.probes if probe["p99_ms"] is not None
                     and probe["error_rate"] == 0 and probe["dropped_iterations"] == 0]
            reference = min(clean, key=lambda probe: probe["p99_ms"])["offered_rps"] if clean else self.warm_rate
            print(f"{self.target}: no passing SLO probe. Diagnostic plateaus use {reference} RPS as the reference.", flush=True)
        plateaus = {}
        for percent in (25, 50, 75, 90):
            rate = max(1, reference * percent // 100)
            plateaus[str(percent)] = self.workload(
                f"plateau-{percent}", rate, int(os.environ["PLATEAU_SECS"]), telemetry=True,
            )
        perf = self.profile(plateaus["90"]["offered_rps"])
        throughput_probe, throughput_failure, throughput_status = search_ceiling(
            lambda rate: self.probe(rate, throughput=True),
            max(ceiling or 0, self.warm_rate), self.min_probe_rate, self.max_probe_rate, stop=cpu_saturated,
        )
        save(self.output / "probes.json", self.probes)
        save(self.output / "throughput-probes.json", self.throughput_probes)
        result = {
            "target": self.target,
            "health_rps": floor,
            "health_errors": health_errors,
            "ceiling_rps": ceiling,
            "ceiling_probe": ceiling_probe,
            "ceiling_fail_rps": first_failure,
            "ceiling_status": ceiling_status,
            "min_probe_rate": self.min_probe_rate,
            "throughput_ceiling": {
                "max_clean_rps": throughput_probe["achieved_rps"] if throughput_probe else None,
                "offered_rps": throughput_probe["offered_rps"] if throughput_probe else None,
                "app_cpu_pct": throughput_probe["telemetry"]["app_cpu_pct"] if throughput_probe else None,
                "p99_ms": throughput_probe["p99_ms"] if throughput_probe else None,
                "error_rate": throughput_probe["error_rate"] if throughput_probe else None,
                "first_failed_rps": throughput_failure,
                "status": throughput_status,
            },
            "plateau_reference_rps": reference,
            "plateau_reference": "slo_ceiling" if ceiling is not None else "diagnostic",
            "warmup": warmup,
            "plateaus": plateaus,
            "perf": perf,
        }
        save(self.output / "summary.json", result)


def cpu_set(spec):
    result = set()
    for part in spec.split(","):
        left, _, right = part.partition("-")
        result.update(range(int(left), int(right or left) + 1))
    return result


if __name__ == "__main__":
    target, app_pid, db_pid, output = sys.argv[1:]
    Benchmark(target, int(app_pid), int(db_pid), Path(output)).run()
