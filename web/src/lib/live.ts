import type { Classification, Enriched, Received, RecentComplaint } from "./api";

/** One event from GET /stream, named as the API sends it. */
export type LiveEvent =
  | { name: "received"; data: Received }
  | { name: "classified" | "review" | "reviewed"; data: Classification }
  | { name: "enriched"; data: Enriched };

export const LIVE_EVENT_NAMES = ["received", "classified", "review", "enriched", "reviewed"] as const;

/** Where a complaint has got to, as the Live feed describes it. */
export type Outcome = "classifying" | "decided" | "waiting" | "reviewed";

export function outcomeOf(complaint: RecentComplaint): Outcome {
  if (complaint.result?.decided_by === "human") {
    return "reviewed";
  }

  if (complaint.status === "needs_review") {
    return "waiting";
  }

  return complaint.status === "done" ? "decided" : "classifying";
}

export type Step = { label: string; done: boolean };

/** The steps a complaint takes, in order, and whether each has happened yet. */
export function stepsOf(complaint: RecentComplaint): Step[] {
  const outcome = outcomeOf(complaint);

  const steps = [
    { label: "Received", done: true },
    { label: "Classified", done: outcome !== "classifying" },
    { label: "Summarised", done: Boolean(complaint.enrichment) },
  ];

  // Only complaints the classifier was unsure about go to a person
  if (outcome === "waiting" || outcome === "reviewed") {
    steps.push({ label: "Reviewed", done: outcome === "reviewed" });
  }

  return steps;
}

/** Which complaints the Live feed shows. */
export type FeedFilter = "all" | "waiting" | "high";

export function matchesFilter(complaint: RecentComplaint, filter: FeedFilter): boolean {
  if (filter === "waiting") {
    return outcomeOf(complaint) === "waiting";
  }

  if (filter === "high") {
    return complaint.enrichment?.urgency === "high";
  }

  return true;
}

/** The complaint that arrived most recently, whatever has happened to the others since. */
export function newestArrival(complaints: RecentComplaint[]): RecentComplaint | undefined {
  let newest: RecentComplaint | undefined;
  for (const complaint of complaints) {
    if (!newest || Date.parse(complaint.received_at) > Date.parse(newest.received_at)) {
      newest = complaint;
    }
  }

  return newest;
}

/** Changes each time the complaint takes another step. */
export function progressOf(complaint: RecentComplaint): string {
  return stepsOf(complaint)
    .map((step) => (step.done ? "1" : "0"))
    .join("");
}

type Progress = Partial<Pick<RecentComplaint, "status" | "result" | "enrichment">>;

export type LiveState = {
  /** Most recently active first, at most `limit` of them. */
  complaints: RecentComplaint[];
  /** What arrived for a complaint before its "received" event, applied once that arrives. */
  early: Record<string, Progress>;
  limit: number;
};

export type LiveAction =
  | { type: "loaded"; complaints: RecentComplaint[] }
  | { type: "event"; event: LiveEvent };

// Events for complaints the page never sees "received" for are dropped past this many
const MAX_EARLY = 200;

export function initialLiveState(complaints: RecentComplaint[], limit = 50): LiveState {
  return { complaints: newestFirst(complaints).slice(0, limit), early: {}, limit };
}

/** Applies a fresh list from GET /complaints/recent, or one event from GET /stream. */
export function liveReducer(state: LiveState, action: LiveAction): LiveState {
  if (action.type === "loaded") {
    return withLoaded(state, action.complaints);
  }

  const { event } = action;

  if (event.name === "received") {
    return withReceived(state, event.data);
  }

  if (event.name === "enriched") {
    return withProgress(state, event.data.complaint_id, { enrichment: event.data.enrichment });
  }

  return withProgress(state, event.data.complaint_id, {
    status: event.data.status,
    result: event.data.result,
  });
}

function withLoaded(state: LiveState, loaded: RecentComplaint[]): LiveState {
  // Complaints the stream added since stay, and an event that arrived while the list was
  // loading is not undone by the list's older copy
  const byId = new Map(state.complaints.map((complaint) => [complaint.complaint_id, complaint]));
  for (const complaint of loaded) {
    const current = byId.get(complaint.complaint_id);
    byId.set(complaint.complaint_id, current ? furthest(current, complaint) : complaint);
  }

  return { ...state, complaints: newestFirst([...byId.values()]).slice(0, state.limit) };
}

function furthest(current: RecentComplaint, loaded: RecentComplaint): RecentComplaint {
  const classified = loaded.result ? loaded : current;

  return {
    ...loaded,
    status: classified.status,
    result: classified.result,
    enrichment: loaded.enrichment ?? current.enrichment,
  };
}

function withReceived(state: LiveState, received: Received): LiveState {
  // A repeated event (a retried message) changes nothing
  if (state.complaints.some((complaint) => complaint.complaint_id === received.complaint_id)) {
    return state;
  }

  const { [received.complaint_id]: progress, ...early } = state.early;

  const complaint: RecentComplaint = {
    ...received,
    status: "queued",
    result: null,
    enrichment: null,
    ...progress,
  };

  return {
    ...state,
    complaints: newestFirst([complaint, ...state.complaints]).slice(0, state.limit),
    early,
  };
}

function withProgress(state: LiveState, complaintId: string, progress: Progress): LiveState {
  const index = state.complaints.findIndex((complaint) => complaint.complaint_id === complaintId);

  if (index === -1) {
    return { ...state, early: rememberEarly(state.early, complaintId, progress) };
  }

  const complaints = [...state.complaints];
  complaints[index] = { ...complaints[index], ...progress };

  return { ...state, complaints };
}

function rememberEarly(early: Record<string, Progress>, complaintId: string, progress: Progress) {
  const updated = { ...early, [complaintId]: { ...early[complaintId], ...progress } };

  // Keys keep the order they were added in, so the oldest are dropped first
  const ids = Object.keys(updated);
  for (const id of ids.slice(0, Math.max(0, ids.length - MAX_EARLY))) {
    delete updated[id];
  }

  return updated;
}

/** When something last happened to a complaint: it arrived, or its result was decided. */
function lastActive(complaint: RecentComplaint): number {
  // Compared as times, since the API may write the same moment with different precision
  const arrived = Date.parse(complaint.received_at);
  const decided = complaint.result?.decided_at ? Date.parse(complaint.result.decided_at) : arrived;

  return Math.max(arrived, decided);
}

function newestFirst(complaints: RecentComplaint[]): RecentComplaint[] {
  return [...complaints].sort(
    (a, b) => lastActive(b) - lastActive(a) || b.complaint_id.localeCompare(a.complaint_id),
  );
}
