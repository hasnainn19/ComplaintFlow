-- Complaints, the classification result for each, and human review decisions.

CREATE EXTENSION IF NOT EXISTS vector;


CREATE TABLE complaints (
    complaint_id   TEXT PRIMARY KEY,
    narrative      TEXT NOT NULL,
    date_received  DATE,
    company        TEXT,
    state          TEXT,
    tags           TEXT[] NOT NULL DEFAULT '{}',
    source         TEXT NOT NULL CHECK (source IN ('replay', 'api')),

    -- CFPB labels, kept for replayed complaints so results can be checked; NULL for API submissions
    true_product   TEXT,
    true_issue     TEXT,

    received_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);


-- One row per complaint; the primary key is what makes reprocessing a message harmless.
CREATE TABLE results (
    complaint_id           TEXT PRIMARY KEY REFERENCES complaints (complaint_id),

    product                TEXT NOT NULL,
    issue                  TEXT NOT NULL,
    urgency                TEXT CHECK (urgency IN ('low', 'medium', 'high')),
    urgency_reason         TEXT,
    summary                TEXT,

    decided_by             TEXT NOT NULL CHECK (decided_by IN ('baseline', 'llm', 'human', 'fallback')),
    status                 TEXT NOT NULL CHECK (status IN ('done', 'needs_review')),
    review_reason          TEXT CHECK (review_reason IN ('low_llm_confidence', 'disagreement', 'invalid_output')),

    baseline_product       TEXT,
    baseline_product_conf  REAL,
    baseline_issue         TEXT,
    baseline_issue_conf    REAL,
    baseline_version       TEXT,

    llm_model              TEXT,
    llm_confidence         REAL,
    input_tokens           INTEGER,
    output_tokens          INTEGER,

    cost_usd               NUMERIC(10, 6) NOT NULL DEFAULT 0,
    latency_ms             INTEGER,

    created_at             TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at             TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX results_status_idx ON results (status);
CREATE INDEX results_created_idx ON results (created_at DESC);


CREATE TABLE reviews (
    id            BIGSERIAL PRIMARY KEY,
    complaint_id  TEXT NOT NULL REFERENCES complaints (complaint_id),
    reviewer      TEXT NOT NULL,
    action        TEXT NOT NULL CHECK (action IN ('confirmed', 'corrected')),
    product       TEXT NOT NULL,
    issue         TEXT NOT NULL,
    urgency       TEXT NOT NULL CHECK (urgency IN ('low', 'medium', 'high')),
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
