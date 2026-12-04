#!/usr/bin/env bash
# Resolve the PostgreSQL DSN once so psql and the applications use the same credentials.
bench_db_env() {
    if [[ -n ${DATABASE_URL:-} ]]; then
        local connection
        connection=$(python3 - <<'PY'
import os
import shlex
from urllib.parse import parse_qs, unquote, urlsplit

url = urlsplit(os.environ["DATABASE_URL"])
if url.scheme not in ("postgres", "postgresql"):
    raise SystemExit("DATABASE_URL must be a PostgreSQL URL")
options = parse_qs(url.query)
settings = {
    "PGHOST": url.hostname,
    "PGPORT": url.port,
    "PGUSER": url.username,
    "PGPASSWORD": url.password,
    "PGDATABASE": url.path.removeprefix("/") or None,
    "PGSSLMODE": options.get("sslmode", [None])[-1],
}
for key, value in settings.items():
    if value is not None:
        print(f"export {key}={shlex.quote(unquote(str(value)))}")
PY
        ) || return
        eval "$connection"
    fi
    : "${PGHOST:=127.0.0.1}" "${PGPORT:=5432}" "${PGUSER:=bench}" "${PGDATABASE:=bench}"
    export PGHOST PGPORT PGUSER PGDATABASE
    if [[ -z ${DATABASE_URL:-} ]]; then
        DATABASE_URL=$(python3 - <<'PY'
import os
from urllib.parse import quote, urlencode

env = os.environ
user = quote(env["PGUSER"], safe="")
password = ":" + quote(env["PGPASSWORD"], safe="") if "PGPASSWORD" in env else ""
host = env["PGHOST"]
if ":" in host:
    host = f"[{host}]"
database = quote(env["PGDATABASE"], safe="")
ssl_mode = "?" + urlencode({"sslmode": env["PGSSLMODE"]}) if "PGSSLMODE" in env else ""
print(f"postgresql://{user}{password}@{host}:{env['PGPORT']}/{database}{ssl_mode}")
PY
        ) || return
        export DATABASE_URL
    fi
}

bench_psql() {
    psql -X -w -v ON_ERROR_STOP=1 "$@"
}
