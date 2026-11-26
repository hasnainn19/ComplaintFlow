"use client";

import { motion } from "motion/react";

import { UrgencyLabel } from "@/components/urgency-label";
import type { RecentComplaint } from "@/lib/api";
import { formatPercent } from "@/lib/format";
import { SOURCE_LABELS } from "@/lib/labels";
import { outcomeOf, stepsOf } from "@/lib/live";

import { OutcomeBadge } from "./outcome-badge";
import { StepTrack } from "./step-track";

type Props = {
  complaint: RecentComplaint;
  onOpen: (complaintId: string) => void;
};

/** One complaint in the Live feed, filled in as it moves through the pipeline. */
export function FeedRow({ complaint, onOpen }: Props) {
  const { result, enrichment } = complaint;

  return (
    <motion.li
      layout="position"
      initial={{ opacity: 0, y: -8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0 }}
      transition={{ duration: 0.25 }}
    >
      <button
        type="button"
        onClick={() => onOpen(complaint.complaint_id)}
        className="block w-full space-y-2 rounded-lg border border-foreground/10 bg-background p-4 text-left text-sm hover:bg-foreground/[0.03] focus-visible:outline-2 focus-visible:outline-foreground/40"
      >
        <span className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
          <span className="flex items-center gap-3 text-xs text-foreground/60">
            {SOURCE_LABELS[complaint.source] ?? complaint.source}
            {enrichment && <UrgencyLabel urgency={enrichment.urgency} className="text-foreground/70" />}
          </span>
          <OutcomeBadge outcome={outcomeOf(complaint)} />
        </span>

        {/* The summary once there is one, since it reads better than the start of the complaint */}
        <span className="line-clamp-2 text-foreground/80">{enrichment?.summary ?? complaint.narrative_preview}</span>

        {result && (
          <span className="block">
            <span className="font-medium">{result.product}</span>
            <span className="text-foreground/70"> · {result.issue}</span>
            <span className="text-xs text-foreground/60"> · {formatPercent(result.confidence)} confident</span>
          </span>
        )}

        <StepTrack steps={stepsOf(complaint)} />
      </button>
    </motion.li>
  );
}
