-- Run audit: one row per run, one row per extract step.
CREATE TABLE IF NOT EXISTS meta.etl_runs (
    run_id      uuid PRIMARY KEY,
    source      text        NOT NULL,
    status      text        NOT NULL CHECK (status IN ('running', 'success', 'failed')),
    started_at  timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz
);

CREATE TABLE IF NOT EXISTS meta.etl_run_steps (
    run_id      uuid        NOT NULL REFERENCES meta.etl_runs (run_id),
    step        text        NOT NULL,
    status      text        NOT NULL CHECK (status IN ('success', 'failed')),
    rows_loaded integer     NOT NULL DEFAULT 0,
    duration_s  numeric(10, 2),
    error       text,
    logged_at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (run_id, step)
);
