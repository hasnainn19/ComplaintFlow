-- The LLM's summary and urgency for each complaint, written separately from its classification.

CREATE TABLE IF NOT EXISTS enrichments (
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

CREATE INDEX IF NOT EXISTS enrichments_narrative_hash_idx ON enrichments (narrative_hash);
CREATE INDEX IF NOT EXISTS enrichments_created_idx ON enrichments (created_at);
