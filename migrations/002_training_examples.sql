-- Labelled training complaints with their embeddings, used to find similar examples
-- for the LLM prompt, and a new review reason for when the LLM cannot be called.
-- Safe to run more than once.

ALTER TABLE results DROP CONSTRAINT IF EXISTS results_review_reason_check;
ALTER TABLE results ADD CONSTRAINT results_review_reason_check
    CHECK (review_reason IN ('low_llm_confidence', 'disagreement', 'invalid_output', 'llm_unavailable'));


-- 512 matches the embedding model's output, shortened from its full 1,536 dimensions
CREATE TABLE IF NOT EXISTS training_examples (
    complaint_id  TEXT PRIMARY KEY,
    product       TEXT NOT NULL,
    issue         TEXT NOT NULL,
    narrative     TEXT NOT NULL,
    embedding     VECTOR(512) NOT NULL
);

-- Finds the nearest examples by cosine distance without comparing against every row
CREATE INDEX IF NOT EXISTS training_examples_embedding_idx
    ON training_examples USING hnsw (embedding vector_cosine_ops);
