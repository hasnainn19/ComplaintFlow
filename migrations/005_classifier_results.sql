-- Lets results hold the fine-tuned classifier's answers: its confidence and model version,
-- decided_by 'model', and the review reason 'low_confidence'.

ALTER TABLE results ADD COLUMN IF NOT EXISTS confidence REAL;
ALTER TABLE results ADD COLUMN IF NOT EXISTS model_version TEXT;

ALTER TABLE results DROP CONSTRAINT IF EXISTS results_decided_by_check;
ALTER TABLE results ADD CONSTRAINT results_decided_by_check
    CHECK (decided_by IN ('baseline', 'llm', 'human', 'baseline_fallback', 'model'));

ALTER TABLE results DROP CONSTRAINT IF EXISTS results_review_reason_check;
ALTER TABLE results ADD CONSTRAINT results_review_reason_check
    CHECK (review_reason IN ('low_llm_confidence', 'disagreement', 'invalid_output', 'llm_unavailable', 'low_confidence'));
