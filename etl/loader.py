"""Load extracted rows into the raw schema. One transaction per extract.

Rows are streamed with COPY into a temporary table, then moved into the target in one
statement, so large extracts load quickly and a failure leaves the target untouched.
"""

from __future__ import annotations

import logging
from uuid import UUID

import psycopg
from psycopg import sql

from etl.extractors import Extract, ExtractResult

log = logging.getLogger(__name__)

RAW_SCHEMA = "raw"
MODES = {"replace_all", "replace_window"}


class EmptyExtractError(RuntimeError):
    """Raised instead of loading nothing: an empty extract usually means a source problem."""


def load(conn: psycopg.Connection, extract: Extract, result: ExtractResult, run_id: UUID) -> int:
    if extract.mode not in MODES:
        raise ValueError(f"{extract.name}: unknown load mode {extract.mode!r}")
    if not result.rows:
        raise EmptyExtractError(f"{extract.name}: source returned no rows; nothing was changed")

    columns = list(result.rows[0].keys())
    for row in result.rows:
        if list(row.keys()) != columns:
            raise ValueError(f"{extract.name}: rows have inconsistent columns")
    if extract.mode == "replace_window" and not (extract.window_column and result.window):
        raise ValueError(f"{extract.name}: replace_window needs a window")

    target = sql.Identifier(RAW_SCHEMA, extract.table)
    tmp = sql.Identifier(f"tmp_{extract.table}")
    all_cols = [*columns, "_run_id", "_source"]
    cols = sql.SQL(", ").join(map(sql.Identifier, all_cols))
    key = sql.SQL(", ").join(map(sql.Identifier, extract.key))

    with conn.transaction(), conn.cursor() as cur:
        cur.execute(sql.SQL(
            "CREATE TEMP TABLE {tmp} (LIKE {target} INCLUDING DEFAULTS) ON COMMIT DROP"
        ).format(tmp=tmp, target=target))
        with cur.copy(sql.SQL("COPY {tmp} ({cols}) FROM STDIN").format(tmp=tmp, cols=cols)) as copy:
            for row in result.rows:
                copy.write_row([row[c] for c in columns] + [run_id, result.source])

        if extract.mode == "replace_all":
            cur.execute(sql.SQL("DELETE FROM {target}").format(target=target))
        else:
            cur.execute(sql.SQL("DELETE FROM {target} WHERE {col} = ANY(%s)").format(
                target=target, col=sql.Identifier(extract.window_column)), (result.window,))
        removed = cur.rowcount

        # DISTINCT ON guards against a source returning the same key twice.
        cur.execute(sql.SQL(
            "INSERT INTO {target} ({cols}) SELECT DISTINCT ON ({key}) {cols} FROM {tmp}"
        ).format(target=target, cols=cols, key=key, tmp=tmp))
        inserted = cur.rowcount

    log.info("%s: replaced %s rows with %s", extract.name, removed, inserted)
    return inserted
