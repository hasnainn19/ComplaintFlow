"use client";

import { motion } from "motion/react";

import type { RecentComplaint } from "@/lib/api";
import { formatPercent } from "@/lib/format";

const SOURCE_LABELS: Record<string, string> = {
  api: "Visitor",
  sample: "Sample",
  feed: "Demo feed",
  replay: "Replay",
};

// Urgency wears a status colour, always beside its label so colour never carries it alone
const URGENCY_STYLES = {
  high: { label: "High urgency", dot: "bg-[#d03b3b]" },
  medium: { label: "Medium urgency", dot: "bg-[#fab219]" },
  low: { label: "Low urgency", dot: "bg-[#0ca30c]" },
} as const;

export function ComplaintCard({ complaint }: { complaint: RecentComplaint }) {
  const { result, enrichment } = complaint;

  return (
    <motion.li
      // The same id in every column, so a card glides to its new column instead of reappearing
      layoutId={complaint.complaint_id}
      layout
      initial={{ opacity: 0, y: -8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0 }}
      transition={{ type: "spring", stiffness: 260, damping: 30 }}
      className="rounded-lg border border-foreground/10 bg-background p-3 text-sm shadow-sm"
    >
      <p className="text-xs text-foreground/60">{SOURCE_LABELS[complaint.source] ?? complaint.source}</p>
      <p className="mt-1 line-clamp-3 text-foreground/80">{complaint.narrative_preview}</p>

      {result && (
        <p className="mt-2 font-medium">
          {result.product}
          <span className="block font-normal text-foreground/70">{result.issue}</span>
        </p>
      )}

      {result && result.decided_by === "model" && complaint.status === "needs_review" && (
        <p className="mt-1 text-xs text-foreground/60">{formatPercent(result.confidence)} confident</p>
      )}

      {enrichment && (
        <p className="mt-2 flex items-center gap-1.5 text-xs">
          <span aria-hidden className={`size-2 rounded-full ${URGENCY_STYLES[enrichment.urgency].dot}`} />
          {URGENCY_STYLES[enrichment.urgency].label}
        </p>
      )}
    </motion.li>
  );
}
