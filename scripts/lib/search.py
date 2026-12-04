"""Shared acceptance rules and rate bracketing for the two load searches."""

import math

READ_P99_MS = 10
WRITE_P99_MS = 25
MIN_REQUESTS_PER_KIND = 100
CLEAN_P99_MS = 50
CLEAN_ERROR_RATE = 0.001
APP_CPU_TARGET_PCT = 90


def sample_sufficient(measurement):
    return min(measurement["read_requests"], measurement["write_requests"]) >= MIN_REQUESTS_PER_KIND


def delivered(measurement):
    return (
        measurement["dropped_iterations"] == 0
        and measurement["requests"] == measurement["iterations"]
        and measurement["iterations"] >= measurement["offered_rps"] * measurement["duration_seconds"] - 1
        and measurement["requests"] == measurement["read_requests"] + measurement["write_requests"]
    )


def slo_passed(measurement):
    return (
        sample_sufficient(measurement) and delivered(measurement)
        and measurement["error_rate"] == 0
        and measurement["read_p99_ms"] is not None and measurement["read_p99_ms"] <= READ_P99_MS
        and measurement["write_p99_ms"] is not None and measurement["write_p99_ms"] <= WRITE_P99_MS
    )


def clean_passed(measurement):
    return (
        sample_sufficient(measurement) and delivered(measurement)
        and measurement["error_rate"] <= CLEAN_ERROR_RATE
        and measurement["p99_ms"] is not None and measurement["p99_ms"] <= CLEAN_P99_MS
    )


def cpu_saturated(measurement):
    return measurement["telemetry"]["app_cpu_pct"] >= APP_CPU_TARGET_PCT


def search_ceiling(probe, start, minimum, maximum, stop=None):
    """Probe returns the accepted sample, or None after confirming failure."""
    if minimum > maximum:
        return None, None, "sample_floor"
    rate = min(max(start, minimum), maximum)
    best = None
    failed = None

    while True:
        measurement = probe(rate)
        if measurement is not None:
            best = measurement
            if stop is not None and stop(best):
                return best, failed, "app_cpu_target"
            if failed is not None:
                break
            if rate == maximum:
                return best, None, "rate_cap"
            rate = min(rate * 2, maximum)
        else:
            failed = rate
            if best is not None:
                break
            if rate == minimum:
                return None, failed, "no_passing_probe"
            rate = max(minimum, rate // 2)

    while failed - best["offered_rps"] > max(10, math.ceil(best["offered_rps"] * 0.05)):
        rate = (best["offered_rps"] + failed) // 2
        measurement = probe(rate)
        if measurement is None:
            failed = rate
        else:
            best = measurement
            if stop is not None and stop(best):
                return best, failed, "app_cpu_target"
    return best, failed, "quality_limit"
