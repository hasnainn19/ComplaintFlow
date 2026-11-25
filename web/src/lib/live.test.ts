import { describe, expect, test } from "vitest";

import type { RecentComplaint } from "./api";
import { initialLiveState, type LiveEvent, liveReducer, type LiveState, stageOf } from "./live";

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

describe("stageOf", () => {
  const at = "2026-11-24T08:00:00Z";

  test("follows the complaint through each step", () => {
    expect(stageOf(stored("a", at))).toBe("received");
    expect(stageOf(stored("a", at, { status: "done", result: RESULT }))).toBe("classified");
    expect(stageOf(stored("a", at, { status: "done", result: RESULT, enrichment: ENRICHMENT }))).toBe("summarised");
  });

  test("a complaint sent to review stays there until a person decides", () => {
    const waiting = stored("a", at, { status: "needs_review", result: RESULT, enrichment: ENRICHMENT });
    const decided = stored("a", at, { status: "done", result: { ...RESULT, decided_by: "human" } });

    expect(stageOf(waiting)).toBe("review");
    expect(stageOf(decided)).toBe("reviewed");
  });

  test("a summary saved before the classification leaves the complaint received", () => {
    expect(stageOf(stored("a", at, { enrichment: ENRICHMENT }))).toBe("received");
  });
});
