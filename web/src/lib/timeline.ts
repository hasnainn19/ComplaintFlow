import type { Complaint } from "./api";

export type TimelineStep = {
  label: string;
  /** When the step happened, or null while it has not. */
  at: string | null;
  /** How long after the complaint arrived, or null while the step has not happened. */
  afterArrivalMs: number | null;
};

/** Each step a complaint has taken or is waiting for, in order. */
export function timelineSteps(complaint: Complaint): TimelineStep[] {
  const { timeline } = complaint;
  const arrived = Date.parse(timeline.received_at);

  const step = (label: string, at: string | null | undefined): TimelineStep => ({
    label,
    at: at ?? null,
    afterArrivalMs: at ? Date.parse(at) - arrived : null,
  });

  const steps = [
    step("Received", timeline.received_at),
    step("Classified", timeline.classified_at),
    step("Summarised", timeline.summarised_at),
  ];

  // Review only applies to complaints the classifier was unsure about
  const reviewed = complaint.result?.decided_by === "human";
  if (complaint.status === "needs_review" || reviewed) {
    steps.push(step("Reviewed by a person", timeline.reviewed_at));
  }

  return steps;
}
