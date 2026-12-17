"""Hybrid indicator search: meaning (embeddings) plus exact words (PostgreSQL full text).

Embeddings catch paraphrases ("vaccination drop-out" -> "Dropout rate Penta 1 - 3");
full text catches codes and acronyms the embedding model barely knows ("Penta", "LLITN", "ANC").
The two rankings are merged with reciprocal rank fusion, which needs no score tuning.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import psycopg

from assistant.embeddings import Embedder

RRF_K = 60  # standard constant: damps the weight of any single top rank

# OR the stemmed terms instead of AND-ing them: a question rarely contains every word of a definition.
TEXT_QUERY = """
    WITH q AS (
        SELECT nullif(replace(plainto_tsquery('english', %(question)s)::text, '&', '|'), '')::tsquery AS query
    )
    SELECT indicator_id
    FROM assistant.indicator_docs, q
    WHERE q.query IS NOT NULL AND tsv @@ q.query
    ORDER BY ts_rank_cd(tsv, q.query) DESC, indicator_id
    LIMIT %(limit)s
"""


@dataclass(frozen=True)
class Match:
    indicator_id: str
    indicator_name: str
    score: float
    vector_rank: int | None
    text_rank: int | None


def reciprocal_rank_fusion(rankings: list[list[str]], k: int = RRF_K) -> dict[str, float]:
    """Sum 1 / (k + rank) over every ranking an item appears in (ranks start at 1)."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return scores


class IndicatorSearch:
    """Loads the whole index once; at this size a matrix product beats any vector index."""

    def __init__(self, conn: psycopg.Connection, embedder: Embedder) -> None:
        self.conn = conn
        self.embedder = embedder
        rows = conn.execute(
            "SELECT indicator_id, indicator_name, embedding, model FROM assistant.indicator_docs ORDER BY indicator_id"
        ).fetchall()
        if not rows:
            raise RuntimeError("The search index is empty: run `python -m assistant index` first")
        models = {r[3] for r in rows}
        if models != {embedder.model_name}:
            raise RuntimeError(f"Index was built with {models}, not {embedder.model_name}: re-run the index")
        self.ids = [r[0] for r in rows]
        self.names = {r[0]: r[1] for r in rows}
        self.matrix = np.array([r[2] for r in rows], dtype=np.float32)

    def find(self, question: str, k: int = 5, candidates: int = 20) -> list[Match]:
        similarity = self.matrix @ self.embedder.embed_query(question)
        vector_ranking = [self.ids[i] for i in np.argsort(-similarity)[:candidates]]
        text_ranking = [r[0] for r in self.conn.execute(TEXT_QUERY, {"question": question, "limit": candidates})]

        fused = reciprocal_rank_fusion([vector_ranking, text_ranking])
        best = sorted(fused, key=lambda i: (-fused[i], i))[:k]
        return [
            Match(
                indicator_id=i,
                indicator_name=self.names[i],
                score=round(fused[i], 4),
                vector_rank=vector_ranking.index(i) + 1 if i in vector_ranking else None,
                text_rank=text_ranking.index(i) + 1 if i in text_ranking else None,
            )
            for i in best
        ]
