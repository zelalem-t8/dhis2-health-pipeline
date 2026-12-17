"""Build or refresh the indicator search index from the dbt marts."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import psycopg
from psycopg.rows import dict_row

from assistant.documents import INDICATOR_QUERY, build_document
from assistant.embeddings import Embedder

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class IndexResult:
    total: int
    embedded: int
    removed: int


def build_index(conn: psycopg.Connection, embedder: Embedder) -> IndexResult:
    """Embed new or changed indicators and drop ones that left the warehouse.

    Unchanged documents (same text and model) are skipped, so the nightly run is cheap.
    """
    with conn.cursor(row_factory=dict_row) as cur:
        docs = [build_document(r) for r in cur.execute(INDICATOR_QUERY)]
    if not docs:
        raise RuntimeError("marts.dim_indicator is empty: run the pipeline before indexing")

    existing = {
        r[0]: (r[1], r[2])
        for r in conn.execute("SELECT indicator_id, content_hash, model FROM assistant.indicator_docs")
    }
    stale = [d for d in docs if existing.get(d.indicator_id) != (d.content_hash, embedder.model_name)]
    gone = sorted(set(existing) - {d.indicator_id for d in docs})

    vectors = embedder.embed_documents([d.content for d in stale]) if stale else []
    with conn.transaction():
        for doc, vec in zip(stale, vectors, strict=True):
            conn.execute(
                """
                INSERT INTO assistant.indicator_docs
                    (indicator_id, indicator_name, content, content_hash, embedding, model, indexed_at)
                VALUES (%s, %s, %s, %s, %s, %s, now())
                ON CONFLICT (indicator_id) DO UPDATE SET
                    indicator_name = excluded.indicator_name, content = excluded.content,
                    content_hash = excluded.content_hash, embedding = excluded.embedding,
                    model = excluded.model, indexed_at = now()
                """,
                (doc.indicator_id, doc.indicator_name, doc.content, doc.content_hash, vec.tolist(),
                 embedder.model_name),
            )
        if gone:
            conn.execute("DELETE FROM assistant.indicator_docs WHERE indicator_id = ANY(%s)", (gone,))
    log.info("Indexed %d indicators: %d embedded, %d removed", len(docs), len(stale), len(gone))
    return IndexResult(total=len(docs), embedded=len(stale), removed=len(gone))
