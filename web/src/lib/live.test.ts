import { describe, expect, test } from "vitest";

import type { RecentComplaint } from "./api";
import {
  initialLiveState,
  type LiveEvent,
  liveReducer,
  type LiveState,
  matchesFilter,
  newestArrival,
  outcomeOf,
  progressOf,
  stepsOf,
} from "./live";

const RESULT = {
  product: "Credit card",
  issue: "Fees or interest",
  confidence: 0.88,
  decided_by: "model" as const,
  review_reason: null,
  decided_at: "2026-11-24T08:00:01Z",
};

const ENRICHMENT = {
  urgency: "medium" as const,
  urgency_reason: "A fee was charged, but no money is at immediate risk.",
  summary: "The customer was charged a late fee despite paying on time.",
};

function received(id: string, at = "2026-11-24T08:00:00Z"): LiveEvent {
  return {
    name: "received",
    data: { complaint_id: id, source: "feed", narrative_preview: "I was charged a late fee.", received_at: at },
  };
}

function classified(id: string, status: "done" | "needs_review" = "done"): LiveEvent {
  return { name: status === "done" ? "classified" : "review", data: { complaint_id: id, status, result: RESULT } };
}

function enriched(id: string): LiveEvent {
  return { name: "enriched", data: { complaint_id: id, enrichment: ENRICHMENT } };
}

function apply(state: LiveState, ...events: LiveEvent[]): LiveState {
  return events.reduce((current, event) => liveReducer(current, { type: "event", event }), state);
}

function stored(id: string, at: string, changes: Partial<RecentComplaint> = {}): RecentComplaint {
  return {
    complaint_id: id,
    narrative_preview: "I was charged a late fee.",
    source: "feed",
    received_at: at,
    status: "queued",
    result: null,
    enrichment: null,
    ...changes,
  };
}

describe("liveReducer", () => {
  test("a received complaint starts queued, newest first", () => {
    const state = apply(
      initialLiveState([]),
      received("a", "2026-11-24T08:00:00Z"),
      received("b", "2026-11-24T08:00:10Z"),
    );

    expect(state.complaints.map((complaint) => complaint.complaint_id)).toEqual(["b", "a"]);
    expect(state.complaints[0].status).toBe("queued");
  });

  test("classification and summary fill in the complaint", () => {
    const state = apply(initialLiveState([]), received("a"), classified("a", "needs_review"), enriched("a"));

    const [complaint] = state.complaints;
    expect(complaint.status).toBe("needs_review");
    expect(complaint.result?.product).toBe("Credit card");
    expect(complaint.enrichment?.urgency).toBe("medium");
  });

  test("a repeated event changes nothing", () => {
    const once = apply(initialLiveState([]), received("a"), classified("a"));

    expect(apply(once, received("a"), classified("a")).complaints).toEqual(once.complaints);
  });

  test("events that arrive before the complaint are applied once it does", () => {
    const early = apply(initialLiveState([]), enriched("a"), classified("a"));

    expect(early.complaints).toEqual([]);

    const state = apply(early, received("a"));

    expect(state.complaints[0].status).toBe("done");
    expect(state.complaints[0].enrichment?.summary).toBe(ENRICHMENT.summary);
    expect(state.early).toEqual({});
  });

  test("only the newest complaints are kept", () => {
    const state = apply(
      initialLiveState([], 2),
      received("a", "2026-11-24T08:00:00Z"),
      received("b", "2026-11-24T08:00:10Z"),
      received("c", "2026-11-24T08:00:20Z"),
    );

    expect(state.complaints.map((complaint) => complaint.complaint_id)).toEqual(["c", "b"]);
  });

  test("times written with different precision still sort by time", () => {
    const state = initialLiveState([
      stored("a", "2026-11-24T08:00:00.5Z"),
      stored("b", "2026-11-24T08:00:01Z"),
    ]);

    expect(state.complaints.map((complaint) => complaint.complaint_id)).toEqual(["b", "a"]);
  });

  test("a complaint reviewed just now comes first, however long ago it arrived", () => {
    const decided = { ...RESULT, decided_by: "human" as const, decided_at: "2026-11-24T09:00:00Z" };

    const state = initialLiveState([
      stored("new", "2026-11-24T08:30:00Z"),
      stored("old", "2026-11-20T08:00:00Z", { status: "done", result: decided }),
    ]);

    expect(state.complaints.map((complaint) => complaint.complaint_id)).toEqual(["old", "new"]);
  });

  test("a reloaded list keeps progress the stream brought in while it loaded", () => {
    const streamed = apply(initialLiveState([]), received("a"), enriched("a"), received("b", "2026-11-24T08:00:30Z"));

    const state = liveReducer(streamed, {
      type: "loaded",
      complaints: [stored("a", "2026-11-24T08:00:00Z", { status: "done", result: RESULT })],
    });

    const byId = Object.fromEntries(state.complaints.map((complaint) => [complaint.complaint_id, complaint]));
    expect(byId.a.status).toBe("done");
    expect(byId.a.enrichment?.urgency).toBe("medium");
    expect(byId.b).toBeDefined();
  });
});

describe("outcomeOf", () => {
  const at = "2026-11-24T08:00:00Z";

  test("a complaint is classifying until its result arrives, even if its summary came first", () => {
    expect(outcomeOf(stored("a", at))).toBe("classifying");
    expect(outcomeOf(stored("a", at, { enrichment: ENRICHMENT }))).toBe("classifying");
    expect(outcomeOf(stored("a", at, { status: "done", result: RESULT }))).toBe("decided");
  });

  test("a complaint sent to review waits until a person decides", () => {
    const waiting = stored("a", at, { status: "needs_review", result: RESULT });
    const reviewed = stored("a", at, { status: "done", result: { ...RESULT, decided_by: "human" } });

    expect(outcomeOf(waiting)).toBe("waiting");
    expect(outcomeOf(reviewed)).toBe("reviewed");
  });
});

describe("stepsOf", () => {
  const at = "2026-11-24T08:00:00Z";
  const labels = (complaint: RecentComplaint) => stepsOf(complaint).map((step) => step.label);
  const done = (complaint: RecentComplaint) => stepsOf(complaint).filter((step) => step.done).length;

  test("a decided complaint has three steps, filled in as they happen", () => {
    const decided = stored("a", at, { status: "done", result: RESULT });

    expect(labels(decided)).toEqual(["Received", "Classified", "Summarised"]);
    expect(done(stored("a", at))).toBe(1);
    expect(done(decided)).toBe(2);
    expect(done({ ...decided, enrichment: ENRICHMENT })).toBe(3);
  });

  test("a complaint sent to review has a fourth step, done once a person decides", () => {
    const waiting = stored("a", at, { status: "needs_review", result: RESULT, enrichment: ENRICHMENT });
    const reviewed = { ...waiting, status: "done" as const, result: { ...RESULT, decided_by: "human" as const } };

    expect(labels(waiting)).toEqual(["Received", "Classified", "Summarised", "Reviewed"]);
    expect(done(waiting)).toBe(3);
    expect(done(reviewed)).toBe(4);
  });

  test("progress changes with each step", () => {
    const queued = stored("a", at);
    const decided = stored("a", at, { status: "done", result: RESULT });

    expect(progressOf(queued)).not.toBe(progressOf(decided));
    expect(progressOf(decided)).not.toBe(progressOf({ ...decided, enrichment: ENRICHMENT }));
  });
});

describe("matchesFilter", () => {
  const at = "2026-11-24T08:00:00Z";
  const decided = stored("a", at, { status: "done", result: RESULT, enrichment: ENRICHMENT });
  const waiting = stored("b", at, { status: "needs_review", result: RESULT });
  const urgent = stored("c", at, { status: "done", result: RESULT, enrichment: { ...ENRICHMENT, urgency: "high" } });

  test("every complaint matches all", () => {
    expect([decided, waiting, urgent].every((complaint) => matchesFilter(complaint, "all"))).toBe(true);
  });

  test("only complaints waiting for a person match waiting", () => {
    expect([decided, waiting, urgent].filter((complaint) => matchesFilter(complaint, "waiting"))).toEqual([waiting]);
  });

  test("only complaints rated high urgency match high", () => {
    expect([decided, waiting, urgent].filter((complaint) => matchesFilter(complaint, "high"))).toEqual([urgent]);
  });
});

describe("newestArrival", () => {
  const complaint = (id: string, receivedAt: string): RecentComplaint => ({
    complaint_id: id,
    narrative_preview: "I was charged a late fee.",
    source: "feed",
    received_at: receivedAt,
    status: "done",
  });

  test("picks the latest arrival, not the first in the list", () => {
    const older = complaint("older", "2026-11-24T08:00:00Z");
    const newer = complaint("newer", "2026-11-24T08:00:10Z");

    expect(newestArrival([older, newer])).toBe(newer);
  });

  test("is undefined for no complaints", () => {
    expect(newestArrival([])).toBeUndefined();
  });
});
