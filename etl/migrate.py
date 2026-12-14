"""Apply SQL migrations in sql/migrations in filename order, once each."""

from __future__ import annotations

import logging

import psycopg

from etl.settings import ROOT

log = logging.getLogger(__name__)
MIGRATIONS_DIR = ROOT / "sql" / "migrations"


def migrate(conn: psycopg.Connection) -> list[str]:
    with conn.transaction():
        conn.execute("CREATE SCHEMA IF NOT EXISTS meta")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS meta.schema_migrations ("
            " version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
        )
    applied = {r[0] for r in conn.execute("SELECT version FROM meta.schema_migrations")}
    done = []
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        if path.name in applied:
            continue
        with conn.transaction():
            conn.execute(path.read_text())
            conn.execute("INSERT INTO meta.schema_migrations (version) VALUES (%s)", (path.name,))
        log.info("Applied migration %s", path.name)
        done.append(path.name)
    return done
