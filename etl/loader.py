"""Load extracted rows into the raw schema. One transaction per extract."""

from __future__ import annotations

import logging
from uuid import UUID

import psycopg
from psycopg import sql

from etl.extractors import Extract, ExtractResult

log = logging.getLogger(__name__)

RAW_SCHEMA = "raw"


class EmptyExtractError(RuntimeError):
    """Raised instead of loading nothing: an empty extract usually means a source problem."""


def load(conn: psycopg.Connection, extract: Extract, result: ExtractResult, run_id: UUID) -> int:
    if not result.rows:
        raise EmptyExtractError(f"{extract.name}: source returned no rows; nothing was changed")

    columns = list(result.rows[0].keys())
    for row in result.rows:
        if list(row.keys()) != columns:
            raise ValueError(f"{extract.name}: rows have inconsistent columns")

    table = sql.Identifier(RAW_SCHEMA, extract.table)
    all_cols = [*columns, "_run_id", "_source"]
    updatable = [c for c in all_cols if c not in extract.key]

    insert = sql.SQL(
        "INSERT INTO {table} ({cols}) VALUES ({vals}) "
        "ON CONFLICT ({key}) DO UPDATE SET {updates}, _loaded_at = now()"
    ).format(
        table=table,
        cols=sql.SQL(", ").join(map(sql.Identifier, all_cols)),
        vals=sql.SQL(", ").join(sql.Placeholder() * len(all_cols)),
        key=sql.SQL(", ").join(map(sql.Identifier, extract.key)),
        updates=sql.SQL(", ").join(
            sql.SQL("{c} = EXCLUDED.{c}").format(c=sql.Identifier(c)) for c in updatable
        ),
    )

    params = [[row[c] for c in columns] + [run_id, result.source] for row in result.rows]

    with conn.transaction():
        with conn.cursor() as cur:
            if extract.mode == "replace_window":
                if not (extract.window_column and result.window):
                    raise ValueError(f"{extract.name}: replace_window needs a window")
                cur.execute(
                    sql.SQL("DELETE FROM {table} WHERE {col} = ANY(%s)").format(
                        table=table, col=sql.Identifier(extract.window_column)),
                    (result.window,),
                )
                log.info("%s: removed %s rows in window %s..%s", extract.name,
                         cur.rowcount, result.window[0], result.window[-1])
            elif extract.mode != "upsert":
                raise ValueError(f"{extract.name}: unknown load mode {extract.mode!r}")
            cur.executemany(insert, params)
    return len(params)
