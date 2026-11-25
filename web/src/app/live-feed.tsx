"use client";

import { AnimatePresence, LayoutGroup, MotionConfig } from "motion/react";

import type { RecentComplaint } from "@/lib/api";
import { type Stage, STAGES, stageOf } from "@/lib/live";
import { type Connection, useLiveComplaints } from "@/lib/use-live-complaints";

import { ComplaintCard } from "./complaint-card";

const STAGE_LABELS: Record<Stage, string> = {
  received: "Received",
  classified: "Classified",
  summarised: "Summarised",
  review: "Waiting for review",
  reviewed: "Reviewed",
};

// Keeps each column short; the heading still counts every complaint in it
const CARDS_PER_COLUMN = 6;

const CONNECTION_STYLES: Record<Connection, { label: string; dot: string }> = {
  connecting: { label: "Connecting", dot: "bg-foreground/30" },
  live: { label: "Live", dot: "bg-[#0ca30c] animate-pulse" },
  reconnecting: { label: "Reconnecting", dot: "bg-[#fab219]" },
  offline: { label: "Offline", dot: "bg-[#d03b3b]" },
};

export function LiveFeed({ initial }: { initial: RecentComplaint[] }) {
  const { complaints, connection } = useLiveComplaints(initial);

  const byStage = Object.fromEntries(
    STAGES.map((stage) => [stage, complaints.filter((complaint) => stageOf(complaint) === stage)]),
  ) as Record<Stage, RecentComplaint[]>;

  return (
    // Animations are skipped for visitors who ask their system for reduced motion
    <MotionConfig reducedMotion="user">
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <p role="status" className="flex items-center gap-2 text-foreground/70">
          <span aria-hidden className={`size-2 rounded-full ${CONNECTION_STYLES[connection].dot}`} />
          {CONNECTION_STYLES[connection].label}
        </p>
        <p className="text-xs text-foreground/60">
          The {complaints.length} newest complaints; each column shows its latest {CARDS_PER_COLUMN}.
        </p>
      </div>

      <LayoutGroup>
        <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
          {STAGES.map((stage) => (
            <section key={stage} aria-labelledby={`stage-${stage}`} className="rounded-xl bg-foreground/[0.03] p-3">
              <h2 id={`stage-${stage}`} className="flex items-baseline justify-between text-sm font-medium">
                {STAGE_LABELS[stage]}
                <span className="text-xs font-normal tabular-nums text-foreground/60">{byStage[stage].length}</span>
              </h2>

              {byStage[stage].length === 0 && <p className="mt-3 text-xs text-foreground/50">None right now</p>}

              <ul className="mt-3 space-y-2">
                <AnimatePresence initial={false}>
                  {byStage[stage].slice(0, CARDS_PER_COLUMN).map((complaint) => (
                    <ComplaintCard key={complaint.complaint_id} complaint={complaint} />
                  ))}
                </AnimatePresence>
              </ul>
            </section>
          ))}
        </div>
      </LayoutGroup>
    </MotionConfig>
  );
}
