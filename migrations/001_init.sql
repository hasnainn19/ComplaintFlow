-- Complaints, the classifier's result for each, the LLM's summary and urgency, and human review decisions.


CREATE TABLE complaints (
    complaint_id   TEXT PRIMARY KEY,
    narrative      TEXT NOT NULL,
    date_received  DATE,
    company        TEXT,
    state          TEXT,
    tags           TEXT[] NOT NULL DEFAULT '{}',
    source         TEXT NOT NULL CHECK (source IN ('replay', 'api', 'sample', 'feed')),

    -- CFPB labels, kept for replayed, sample and feed complaints so results can be checked; NULL for API submissions
    true_product   TEXT,
    true_issue     TEXT,

    received_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);


-- One row per complaint; the primary key is what makes reprocessing a message harmless.
CREATE TABLE results (
    complaint_id   TEXT PRIMARY KEY REFERENCES complaints (complaint_id),

    product        TEXT NOT NULL,
    issue          TEXT NOT NULL,

    -- The classifier's probability for its chosen pair, and which model gave it
    confidence     REAL NOT NULL,
    model_version  TEXT NOT NULL,

    decided_by     TEXT NOT NULL CHECK (decided_by IN ('model', 'human')),
    status         TEXT NOT NULL CHECK (status IN ('done', 'needs_review')),
    review_reason  TEXT CHECK (review_reason IN ('low_confidence')),

    latency_ms     INTEGER,

    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX results_status_idx ON results (status);
CREATE INDEX results_created_idx ON results (created_at DESC);


-- The LLM's summary and urgency for each complaint, written separately from its classification.
CREATE TABLE enrichments (
    complaint_id    TEXT PRIMARY KEY REFERENCES complaints (complaint_id),

    -- Hash of the trimmed, lower-cased text, so an answer for the same text can be reused
    narrative_hash  TEXT NOT NULL,

    urgency         TEXT NOT NULL CHECK (urgency IN ('low', 'medium', 'high')),
    urgency_reason  TEXT NOT NULL,
    summary         TEXT NOT NULL,

    -- Tokens and cost are 0 when an earlier answer was reused instead of calling the LLM
    llm_model       TEXT NOT NULL,
    input_tokens    INTEGER NOT NULL,
    output_tokens   INTEGER NOT NULL,
    cost_usd        NUMERIC(10, 6) NOT NULL,
    latency_ms      INTEGER,

    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX enrichments_narrative_hash_idx ON enrichments (narrative_hash);
CREATE INDEX enrichments_created_idx ON enrichments (created_at);


CREATE TABLE reviews (
    id            BIGSERIAL PRIMARY KEY,
    complaint_id  TEXT NOT NULL REFERENCES complaints (complaint_id),
    reviewer      TEXT NOT NULL,
    action        TEXT NOT NULL CHECK (action IN ('confirmed', 'corrected')),
    product       TEXT NOT NULL,
    issue         TEXT NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
