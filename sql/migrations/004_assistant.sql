-- Search index for the "Ask your health data" assistant: one document per
-- indicator, with a dense embedding and a full-text vector for hybrid search.
-- 76 documents are compared in memory, so embeddings are a plain real[]
-- rather than a pgvector column; no database extension is needed.
CREATE SCHEMA IF NOT EXISTS assistant;

CREATE TABLE IF NOT EXISTS assistant.indicator_docs (
    indicator_id   text PRIMARY KEY,
    indicator_name text        NOT NULL,
    content        text        NOT NULL,
    content_hash   text        NOT NULL,
    embedding      real[]      NOT NULL,
    model          text        NOT NULL,
    tsv            tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED,
    indexed_at     timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS indicator_docs_tsv_idx ON assistant.indicator_docs USING gin (tsv);
