"""Run extracts end to end and record every run and step in meta.etl_runs / meta.etl_run_steps."""

from __future__ import annotations

import logging
import time
import uuid

import psycopg

from etl.dhis2_client import Dhis2Client
from etl.extractors import EXTRACTS, EXTRACTS_BY_NAME, Extract
from etl.loader import load
from etl.settings import Settings

log = logging.getLogger(__name__)


def select_extracts(only: list[str] | None) -> list[Extract]:
    if not only:
        return EXTRACTS
    unknown = [n for n in only if n not in EXTRACTS_BY_NAME]
    if unknown:
        raise SystemExit(f"Unknown extract(s): {unknown}. Choose from {list(EXTRACTS_BY_NAME)}")
    return [EXTRACTS_BY_NAME[n] for n in only]


def run(settings: Settings, conn: psycopg.Connection, only: list[str] | None = None) -> bool:
    """Run the selected extracts. Returns True when every step succeeded."""
    client = Dhis2Client(settings.dhis2)
    run_id = uuid.uuid4()
    conn.execute(
        "INSERT INTO meta.etl_runs (run_id, source, status) VALUES (%s, %s, 'running')",
        (run_id, settings.dhis2.base_url),
    )
    conn.commit()
    log.info("Run %s started against %s", run_id, settings.dhis2.base_url)

    ok = True
    for extract in select_extracts(only):
        started = time.monotonic()
        rows, error, status = 0, None, "success"
        try:
            result = extract.fetch(client, settings)
            rows = load(conn, extract, result, run_id)
            log.info("%-26s %6s rows  %.1fs", extract.name, rows, time.monotonic() - started)
        except Exception as exc:  # record and continue with the next extract
            conn.rollback()
            ok, status, error = False, "failed", f"{type(exc).__name__}: {exc}"[:2000]
            log.error("%s failed: %s", extract.name, error)
        conn.execute(
            "INSERT INTO meta.etl_run_steps (run_id, step, status, rows_loaded, duration_s, error)"
            " VALUES (%s, %s, %s, %s, %s, %s)",
            (run_id, extract.name, status, rows, round(time.monotonic() - started, 2), error),
        )
        conn.commit()

    conn.execute(
        "UPDATE meta.etl_runs SET status = %s, finished_at = now() WHERE run_id = %s",
        ("success" if ok else "failed", run_id),
    )
    conn.commit()
    log.info("Run %s finished: %s", run_id, "success" if ok else "FAILED")
    return ok
