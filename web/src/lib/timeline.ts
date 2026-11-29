import type { Complaint } from "./api";

export type TimelineStep = {
  label: string;
  /** What to show instead while the step has not happened. */
  pendingLabel: string;
  /** When the step happened, or null while it has not. */
  at: string | null;
  /** How long after the complaint arrived, or null while the step has not happened. */
  afterArrivalMs: number | null;
};

/** Each step a complaint has taken or is waiting for, in order. */
export function timelineSteps(complaint: Complaint): TimelineStep[] {
  const { timeline } = complaint;
  const arrived = Date.parse(timeline.received_at);

  const step = (label: string, pendingLabel: string, at: string | null | undefined): TimelineStep => ({
    label,
    pendingLabel,
    at: at ?? null,
    afterArrivalMs: at ? Date.parse(at) - arrived : null,
  });

  const steps = [
    step("Received", "Received", timeline.received_at),
    step("Classified", "Classifying", timeline.classified_at),
    step("Summarised", "Waiting for a summary", timeline.summarised_at),
  ];

  // Review only applies to complaints the classifier was unsure about
  const reviewed = complaint.result?.decided_by === "human";
  if (complaint.status === "needs_review" || reviewed) {
    steps.push(step("Reviewed by a person", "Waiting for a reviewer", timeline.reviewed_at));
  }

  return steps;
}
