#!/usr/bin/env python3
"""Check exact HTTP responses against database fixtures and audit isolated request batches."""

import http.client
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SEED_COUNT = 2_000_000
TX_CONTROL = re.compile(r"^(BEGIN|START TRANSACTION|COMMIT|END|ROLLBACK|SAVEPOINT|RELEASE)\b", re.I)
SESSION_CONTROL = re.compile(r"^(SET|RESET|DISCARD|DEALLOCATE)\b", re.I)
ITEMS = """
SELECT coalesce(json_agg(item ORDER BY id DESC), '[]'::json)
FROM (
    SELECT c.id, json_build_object(
        'id', c.id, 'body', c.body,
        'created_at', to_char(c.created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"'),
        'author', json_build_object('id', a.id, 'name', a.name, 'handle', a.handle)
    ) AS item
    FROM chirps c JOIN authors a ON a.id = c.author_id
    WHERE {predicate}
) AS items
"""
STATEMENTS = """
SELECT coalesce(json_agg(json_build_object(
    'query', query, 'calls', calls, 'rows', rows, 'toplevel', toplevel
) ORDER BY query), '[]'::json)
FROM pg_stat_statements
WHERE dbid = (SELECT oid FROM pg_database WHERE datname=current_database())
  AND userid = (SELECT oid FROM pg_roles WHERE rolname=current_user)
  AND query NOT ILIKE '%pg_stat_statements%'
"""


def sql(statement):
    return subprocess.check_output(
        ["psql", "-X", "-w", "-Atq", "-v", "ON_ERROR_STOP=1", "-c", statement], text=True
    ).strip()


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def object_without_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"duplicate JSON key {key!r}")
        result[key] = value
    return result


def same_json(actual, expected):
    return json.dumps(actual, sort_keys=True) == json.dumps(expected, sort_keys=True)


class Client:
    def __init__(self):
        self.connection = http.client.HTTPConnection("127.0.0.1", 8080, timeout=5)

    def send(self, path, status, payload=None, expected=None, method=None, parse=True):
        method = method or ("GET" if payload is None else "POST")
        body = json.dumps(payload) if payload is not None else None
        headers = {"Accept": "application/json", "Accept-Encoding": "gzip"}
        if method == "POST":
            headers["Content-Type"] = "application/json"
        self.connection.request(method, path, body=body, headers=headers)
        response = self.connection.getresponse()
        raw = response.read()
        label = f"{method} {path}"
        require(response.status == status, f"{label} expected {status}, got {response.status}: {raw[:500]!r}")
        require(response.version == 11, f"{label} requires HTTP/1.1")
        require(response.getheader("Content-Type") == "application/json", f"{label} wrong Content-Type")
        require(response.getheader("Content-Encoding") is None, f"{label} enabled compression")
        require(response.getheader("Set-Cookie") is None, f"{label} started a cookie session")
        require(not response.will_close, f"{label} closed the keep-alive connection")
        if not parse:
            return None
        value = json.loads(raw, object_pairs_hook=object_without_duplicate_keys)
        if expected is not None:
            require(same_json(value, expected), f"{label} JSON mismatch: {str(value)[:500]}")
        return value


def fixture(predicate):
    return json.loads(sql(ITEMS.format(predicate=predicate)))


def page(items, next_cursor):
    return {"data": items, "next_cursor": next_cursor}


def http_contract(client):
    latest = fixture("c.id BETWEEN 1999951 AND 2000000")
    earliest = fixture("c.id <= 2")
    require(len(latest) == 50 and len(earliest) == 2, "Seed database first with db/init_db.sh")
    client.send("/health", 200, expected={"ok": True})
    feed = "/api/v1/chirps"
    client.send(feed, 200, expected=page(latest[:20], 1999981))
    client.send(feed + "?limit=10&cursor=1999981", 200, expected=page(latest[20:30], 1999971))
    client.send(feed + "?limit=0", 200, expected=page(latest[:1], 2000000))
    client.send(feed + "?limit=99", 200, expected=page(latest, 1999951))
    client.send(feed + "?cursor=3", 200, expected=page(earliest, None))
    client.send(feed + "?cursor=1", 200, expected=page([], None))
    client.send(feed + "/1999999", 200, expected=latest[1])
    for id_value in ("999999999", "invalid", "9223372036854775808", "0"):
        client.send(feed + "/" + id_value, 404, expected={"error": "not_found"})

    body = "benchmark message"
    created = client.send(feed, 201, {"author_id": 123, "body": "  " + body + " \t"})
    require(created.get("id") == SEED_COUNT + 1 and created.get("body") == body, "Unexpected create values")
    require(created.get("author") == {"id": 123, "name": "Author 123", "handle": "author_123"}, "Unexpected author")
    require(re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", created["created_at"]), "Timestamp format")
    require(same_json(created, fixture(f"c.id = {SEED_COUNT + 1}")[0]), "Created JSON differs from persisted row")
    client.send(feed + f"/{SEED_COUNT + 1}", 200, expected=created)

    for invalid in (
        {"author_id": 123, "body": ""},
        {"author_id": 123, "body": "\u00a0\t"},
        {"author_id": 123, "body": "é" * 281},
        {"author_id": 123, "body": 20},
        {"author_id": 123, "body": "a\0b"},
        {"author_id": 0, "body": body},
        {"author_id": 123.5, "body": body},
        {"author_id": "123", "body": body},
        {"author_id": 50001, "body": body},
    ):
        client.send(feed, 422, invalid, expected={"error": "validation"})


def normalize(query):
    return " ".join(query.rstrip().rstrip(";").split())


def batch(client, operation, count, path, status, payload=None):
    sql("SELECT pg_stat_statements_reset()")
    for _ in range(count):
        client.send(path, status, payload, parse=False)
    statements = json.loads(sql(STATEMENTS))
    nested = [row for row in statements if not row["toplevel"]]
    top_level = [row for row in statements if row["toplevel"]]
    transactions = [row for row in top_level if TX_CONTROL.match(row["query"])]
    sessions = [row for row in top_level if SESSION_CONTROL.match(row["query"])]
    application = [row for row in top_level if row not in transactions and row not in sessions]
    calls = sum(row["calls"] for row in application)
    return {
        "operation": operation,
        "requests": count,
        "application_calls": calls,
        "queries_per_request": calls / count,
        "application_statements": application,
        "transaction_control_statements": transactions,
        "session_control_statements": sessions,
        "nested_server_statements": nested,
    }


def audit(client, track):
    feed = "/api/v1/chirps"
    batches = [
        batch(client, "health", 20, "/health", 200),
        batch(client, "feed", 50, feed, 200),
        batch(client, "feed_cursor", 50, feed + "?limit=20&cursor=1999981", 200),
        batch(client, "detail", 100, feed + "/1999999", 200),
        batch(client, "create", 20, feed, 201, {"author_id": 123, "body": "benchmark audit"}),
    ]
    require(batches[0]["application_calls"] == 0, f"Health touched the database: {batches[0]}")
    for result in batches[1:]:
        require(result["application_calls"] > 0, f"No application SQL recorded: {result}")
        if track == "A":
            expected = normalize((ROOT / "db/sql" / (result["operation"] + ".sql")).read_text())
            actual = {normalize(row["query"]) for row in result["application_statements"]}
            require(result["queries_per_request"] == 1, f"Track A query count mismatch: {result}")
            require(actual == {expected}, f"Track A SQL mismatch for {result['operation']}: {actual!r}")
    app_calls = sum(item["application_calls"] for item in batches[1:])
    requests = sum(item["requests"] for item in batches[1:])
    return batches, app_calls / requests


def main():
    target, track, output = sys.argv[1:]
    client = Client()
    try:
        http_contract(client)
        batches, average = audit(client, track)
    finally:
        client.connection.close()
    result = {
        "target": target,
        "track": track,
        "http_contract": "PASS",
        "sql_audit": "PASS",
        "queries_per_request": average,
        "batches": batches,
    }
    Path(output).write_text(json.dumps(result, indent=2) + "\n")
    print(f"{target}: HTTP PASS, SQL PASS ({average:.2f} queries/request)")


if __name__ == "__main__":
    main()
