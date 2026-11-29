import { describe, expect, test } from "vitest";

import type { Complaint } from "./api";
import { timelineSteps } from "./timeline";

const RESULT = {
  product: "Credit card",
  issue: "Fees or interest",
  confidence: 0.21,
  decided_by: "model" as const,
  review_reason: "low_confidence" as const,
  decided_at: "2026-11-24T08:00:00.3Z",
};

function complaint(changes: Partial<Complaint> = {}): Complaint {
  return {
    complaint_id: "feed-1",
    narrative: "I was charged a late fee even though I paid on time.",
    source: "feed",
    received_at: "2026-11-24T08:00:00Z",
    status: "queued",
    timeline: { received_at: "2026-11-24T08:00:00Z" },
    ...changes,
  };
}

describe("timelineSteps", () => {
  test("a new complaint has arrived and waits for the rest", () => {
    const steps = timelineSteps(complaint());

    expect(steps.map((step) => step.label)).toEqual(["Received", "Classified", "Summarised"]);
    expect(steps[0].afterArrivalMs).toBe(0);
    expect(steps[1]).toMatchObject({ at: null, afterArrivalMs: null });
  });

  test("each step is timed from the complaint's arrival", () => {
    const steps = timelineSteps(
      complaint({
        status: "done",
        result: { ...RESULT, confidence: 0.9, review_reason: null },
        timeline: {
          received_at: "2026-11-24T08:00:00Z",
          classified_at: "2026-11-24T08:00:00.3Z",
          summarised_at: "2026-11-24T08:00:02.1Z",
        },
      }),
    );

    expect(steps.map((step) => step.afterArrivalMs)).toEqual([0, 300, 2100]);
  });

  test("a complaint sent to review also waits for a person", () => {
    const waiting = timelineSteps(complaint({ status: "needs_review", result: RESULT }));
    const reviewed = timelineSteps(
      complaint({
        status: "done",
        result: { ...RESULT, decided_by: "human" },
        timeline: { received_at: "2026-11-24T08:00:00Z", reviewed_at: "2026-11-24T08:04:00Z" },
      }),
    );

    expect(waiting.at(-1)).toMatchObject({ pendingLabel: "Waiting for a reviewer", at: null });
    expect(reviewed.at(-1)?.afterArrivalMs).toBe(240_000);
  });
});
