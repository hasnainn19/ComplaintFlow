import type { Outcome } from "@/lib/live";

const BADGES: Partial<Record<Outcome, { label: string; dot: string }>> = {
  classifying: { label: "Classifying", dot: "bg-foreground/30 motion-safe:animate-pulse" },
  waiting: { label: "Waiting for review", dot: "border border-[#fab219]" },
  reviewed: { label: "Reviewed by a person", dot: "bg-[#fab219]" },
};

/** Where a complaint has got to, as a dot and a few words, unless it was decided automatically. */
export function OutcomeBadge({ outcome }: { outcome: Outcome }) {
  const badge = BADGES[outcome];
  if (!badge) {
    return null;
  }

  return (
    <span className="flex shrink-0 items-center gap-1.5 text-xs text-foreground/70">
      <span aria-hidden className={`size-2 rounded-full ${badge.dot}`} />
      {badge.label}
    </span>
  );
}
