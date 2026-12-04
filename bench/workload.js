import http from 'k6/http';
import exec from 'k6/execution';

const base = __ENV.BENCH_URL || 'http://127.0.0.1:8080';
const rate = Number(__ENV.BENCH_RATE);
const duration = Number(__ENV.BENCH_DURATION);
const seed = Number(__ENV.BENCH_SEED || 20260101);
const preAllocatedVUs = Math.max(64, Math.ceil(rate * 0.035));
const readP99Ms = Number(__ENV.BENCH_READ_P99_MS || 10);
const writeP99Ms = Number(__ENV.BENCH_WRITE_P99_MS || 25);

export const options = {
  noConnectionReuse: false,
  noVUConnectionReuse: false,
  discardResponseBodies: true,
  summaryTrendStats: ['p(50)', 'p(95)', 'p(99)', 'p(99.9)'],
  thresholds: {
    'http_req_duration{kind:read}': [`p(99)<=${readP99Ms}`],
    'http_req_duration{kind:write}': [`p(99)<=${writeP99Ms}`],
    // Include tagged request counts in the end-of-test summary.
    'http_reqs{kind:read}': ['count>=0'],
    'http_reqs{kind:write}': ['count>=0'],
  },
  scenarios: {
    chirps: {
      executor: 'constant-arrival-rate',
      rate,
      timeUnit: '1s',
      duration: `${duration}s`,
      preAllocatedVUs,
      maxVUs: Math.max(preAllocatedVUs, Math.min(4096, Math.max(256, Math.ceil(rate * 0.12)))),
      gracefulStop: '4s',
    },
  },
};

const expectOK = http.expectedStatuses(200);
const expectCreated = http.expectedStatuses(201);
const reads = { timeout: '3s', redirects: 0, responseCallback: expectOK };
const writes = {
  ...reads,
  responseCallback: expectCreated,
  headers: { 'Content-Type': 'application/json' },
};
const chirps = `${base}/api/v1/chirps`;
const message = 'A benchmark chirp records a short observation during the afternoon walk. The trail was quiet and the sky stayed clear. ';

function random(n) {
  n = Math.imul(n ^ (n >>> 16), 0x7feb352d);
  n = Math.imul(n ^ (n >>> 15), 0x846ca68b);
  return (n ^ (n >>> 16)) >>> 0;
}

export default function () {
  const iteration = exec.scenario.iterationInTest;
  const choice = (iteration * 7 + seed) % 10;
  const value = random(iteration + seed);
  if (choice < 4) {
    http.get(chirps, { ...reads, tags: { name: 'feed', kind: 'read' } });
  } else if (choice < 7) {
    const cursor = 1500000 + (value % 500001);
    http.get(`${chirps}?limit=20&cursor=${cursor}`, { ...reads, tags: { name: 'feed_cursor', kind: 'read' } });
  } else if (choice < 9) {
    const hot = value % 5 !== 0;
    const id = hot ? 1900001 + (random(value) % 100000) : 1 + (random(value) % 1900000);
    http.get(`${chirps}/${id}`, { ...reads, tags: { name: 'detail', kind: 'read' } });
  } else {
    const body = `${message}${value}`.padEnd(120, '.').slice(0, 120);
    http.post(chirps, JSON.stringify({ author_id: 1 + (value % 50000), body }), {
      ...writes,
      tags: { name: 'create', kind: 'write' },
    });
  }
}

export function handleSummary(data) {
  const { metrics } = data;
  const latency = metrics.http_req_duration?.values || {};
  const summary = {
    offered_rps: rate,
    duration_seconds: duration,
    elapsed_seconds: data.state.testRunDurationMs / 1000,
    requests: metrics.http_reqs?.values.count || 0,
    iterations: metrics.iterations?.values.count || 0,
    achieved_rps: metrics.http_reqs?.values.rate || 0,
    error_rate: metrics.http_req_failed?.values.rate ?? 1,
    dropped_iterations: metrics.dropped_iterations?.values.count || 0,
    read_requests: metrics['http_reqs{kind:read}']?.values.count || 0,
    write_requests: metrics['http_reqs{kind:write}']?.values.count || 0,
    read_p99_ms: metrics['http_req_duration{kind:read}']?.values['p(99)'] ?? null,
    write_p99_ms: metrics['http_req_duration{kind:write}']?.values['p(99)'] ?? null,
    p50_ms: latency['p(50)'] ?? null,
    p95_ms: latency['p(95)'] ?? null,
    p99_ms: latency['p(99)'] ?? null,
    p99_9_ms: latency['p(99.9)'] ?? null,
  };
  return { [__ENV.BENCH_SUMMARY]: JSON.stringify(summary, null, 2) + '\n' };
}
