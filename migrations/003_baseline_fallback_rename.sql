-- Renames the decided_by value 'fallback' to 'baseline_fallback', which says whose answer was used.
-- Safe to run more than once.

ALTER TABLE results DROP CONSTRAINT IF EXISTS results_decided_by_check;

UPDATE results SET decided_by = 'baseline_fallback' WHERE decided_by = 'fallback';

ALTER TABLE results ADD CONSTRAINT results_decided_by_check
    CHECK (decided_by IN ('baseline', 'llm', 'human', 'baseline_fallback'));
