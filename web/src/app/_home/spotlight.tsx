"use client";

import { AnimatePresence, motion } from "motion/react";

import { ReceivedTime } from "@/components/received-time";
import { UrgencyLabel } from "@/components/urgency-label";
import type { RecentComplaint } from "@/lib/api";
import { formatDuration, formatPercent } from "@/lib/format";
import { SOURCE_LABELS } from "@/lib/labels";
import { outcomeOf } from "@/lib/live";
import { timelineSteps } from "@/lib/timeline";
import { useFollowedComplaint } from "@/lib/use-followed-complaint";

import { OutcomeBadge } from "./outcome-badge";

type Props = {
  complaint: RecentComplaint;
  onOpen: (complaintId: string) => void;
};

/** The newest complaint, built up as each step finishes, replaced when the next one arrives. */
export function Spotlight({ complaint, onOpen }: Props) {
  return (
    <AnimatePresence mode="wait" initial={false}>
      <motion.div
        key={complaint.complaint_id}
        initial={{ opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        exit={{ opacity: 0, y: -8 }}
        transition={{ duration: 0.25 }}
      >
        <SpotlightCard complaint={complaint} onOpen={onOpen} />
      </motion.div>
    </AnimatePresence>
  );
}

function SpotlightCard({ complaint, onOpen }: Props) {
  const { result, enrichment } = complaint;

  // The feed's copy has no timings, so the full complaint is followed for them
  const followed = useFollowedComplaint(complaint.complaint_id);
  const timings = followed
    ? timelineSteps(followed).filter((step) => step.label !== "Received" && step.afterArrivalMs !== null)
    : [];

  return (
    <button
      type="button"
      onClick={() => onOpen(complaint.complaint_id)}
      className="block w-full rounded-xl border border-foreground/15 bg-foreground/[0.02] p-5 text-left transition-colors hover:bg-foreground/[0.04] focus-visible:outline-2 focus-visible:outline-foreground/40"
    >
      <span className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 text-xs text-foreground/60">
        <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <span>
            {SOURCE_LABELS[complaint.source] ?? complaint.source} · <ReceivedTime at={complaint.received_at} />
          </span>
          {enrichment && (
            <Appear>
              <UrgencyLabel urgency={enrichment.urgency} className="text-foreground/70" />
            </Appear>
          )}
        </span>
        <OutcomeBadge outcome={outcomeOf(complaint)} />
      </span>

      {/* The summary once there is one, since it reads better than the start of the complaint */}
      <span className="mt-3 line-clamp-3 text-base leading-relaxed text-foreground/90">
        {enrichment?.summary ?? complaint.narrative_preview}
      </span>

      <span className="mt-3 block">
        {result ? (
          <Appear>
            <span className="font-medium">{result.product}</span>
            <span className="text-foreground/70"> · {result.issue}</span>
            <span className="text-xs text-foreground/60"> · {formatPercent(result.confidence)} confident</span>
          </Appear>
        ) : (
          <Pending label="Classifying…" />
        )}
      </span>

      {!enrichment && (
        <span className="mt-2 block">
          <Pending label="Waiting for a summary…" />
        </span>
      )}

      {timings.length > 0 && (
        <span className="mt-3 block text-xs text-foreground/60">
          {timings.map((step) => `${step.label} in ${formatDuration(step.afterArrivalMs)}`).join(" · ")}
        </span>
      )}
    </button>
  );
}

/** Fades in what a step has just added. */
function Appear({ children }: { children: React.ReactNode }) {
  return (
    <motion.span initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.3 }}>
      {children}
    </motion.span>
  );
}

/** A placeholder for a step that has not finished yet. */
function Pending({ label }: { label: string }) {
  return (
    <span className="flex items-center gap-2 text-sm text-foreground/60">
      <span aria-hidden className="h-3 w-32 rounded bg-foreground/10 motion-safe:animate-pulse" />
      {label}
    </span>
  );
}
