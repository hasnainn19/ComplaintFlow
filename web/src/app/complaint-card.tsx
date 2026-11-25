"use client";

import { motion } from "motion/react";

import type { RecentComplaint } from "@/lib/api";
import { formatPercent } from "@/lib/format";
import { SOURCE_LABELS, URGENCY_STYLES } from "@/lib/labels";

type Props = {
  complaint: RecentComplaint;
  onOpen: (complaintId: string) => void;
};

export function ComplaintCard({ complaint, onOpen }: Props) {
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
      className="rounded-lg border border-foreground/10 bg-background text-sm shadow-sm"
    >
      <button
        type="button"
        onClick={() => onOpen(complaint.complaint_id)}
        className="block w-full rounded-lg p-3 text-left hover:bg-foreground/[0.03] focus-visible:outline-2 focus-visible:outline-foreground/40"
      >
        <span className="block text-xs text-foreground/60">{SOURCE_LABELS[complaint.source] ?? complaint.source}</span>
        <span className="mt-1 line-clamp-3 text-foreground/80">{complaint.narrative_preview}</span>

        {result && (
          <span className="block mt-2 font-medium">
            {result.product}
            <span className="block font-normal text-foreground/70">{result.issue}</span>
          </span>
        )}

        {result && result.decided_by === "model" && complaint.status === "needs_review" && (
          <span className="block mt-1 text-xs text-foreground/60">{formatPercent(result.confidence)} confident</span>
        )}

        {enrichment && (
          <span className="mt-2 flex items-center gap-1.5 text-xs">
            <span aria-hidden className={`size-2 rounded-full ${URGENCY_STYLES[enrichment.urgency].dot}`} />
            {URGENCY_STYLES[enrichment.urgency].label}
          </span>
        )}
      </button>
    </motion.li>
  );
}
