"use client";

import { AnimatePresence, LayoutGroup, MotionConfig } from "motion/react";
import Link from "next/link";
import { useState } from "react";

import type { RecentComplaint, Stats } from "@/lib/api";
import { formatCount } from "@/lib/format";
import { type LiveEvent, type Stage, STAGES, stageOf } from "@/lib/live";
import { type Connection, useLiveComplaints } from "@/lib/use-live-complaints";
import { useStats } from "@/lib/use-stats";

import { ComplaintCard } from "./complaint-card";
import { ComplaintPanel } from "./complaint-panel";
import { EVENT_EDGES, type EdgeId, PipelineDiagram } from "./pipeline-diagram";

const STAGE_LABELS: Record<Stage, string> = {
  received: "Received",
  classified: "Classified",
  summarised: "Summarised",
  review: "Waiting for review",
  reviewed: "Reviewed",
};

// Keeps each column short; its heading counts every complaint at that stage
const CARDS_PER_COLUMN = 6;

const CONNECTION_STYLES: Record<Connection, { label: string; dot: string }> = {
  connecting: { label: "Connecting", dot: "bg-foreground/30" },
  live: { label: "Live", dot: "bg-[#0ca30c] animate-pulse" },
  reconnecting: { label: "Reconnecting", dot: "bg-[#fab219]" },
  offline: { label: "Offline", dot: "bg-[#d03b3b]" },
};

function totals(stats: Stats) {
  return [
    { label: "Complaints", value: stats.complaints },
    { label: "Classified", value: stats.classified },
    { label: "Waiting for review", value: stats.needs_review },
    { label: "Summarised", value: stats.enriched },
  ];
}

type Props = {
  initial: RecentComplaint[];
  initialStats: Stats;
};

export function LiveFeed({ initial, initialStats }: Props) {
  const { stats, refreshSoon } = useStats(initialStats);
  const [pulses, setPulses] = useState<Partial<Record<EdgeId, number>>>({});

  const showEvent = (event: LiveEvent) => {
    refreshSoon();

    setPulses((current) => {
      const next = { ...current };
      for (const edge of EVENT_EDGES[event.name]) {
        next[edge] = (next[edge] ?? 0) + 1;
      }

      return next;
    });
  };

  const { complaints, connection } = useLiveComplaints(initial, showEvent);

  const [openId, setOpenId] = useState<string | null>(null);
  const open = complaints.find((complaint) => complaint.complaint_id === openId);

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
          Totals cover the whole pipeline; each column shows its {CARDS_PER_COLUMN} most recently active
          complaints.
        </p>
      </div>

      {/* The diagram needs room; narrow screens get its totals as a list instead */}
      <div className="mt-4 hidden md:block">
        <PipelineDiagram stats={stats} pulses={pulses} />
      </div>

      <dl className="mt-4 grid grid-cols-2 gap-2 text-sm md:hidden">
        {totals(stats).map(({ label, value }) => (
          <div key={label} className="rounded-lg bg-foreground/[0.03] p-3">
            <dt className="text-xs text-foreground/60">{label}</dt>
            <dd className="text-lg font-semibold tabular-nums">{formatCount(value)}</dd>
          </div>
        ))}
      </dl>

      <LayoutGroup>
        {/* Narrower screens swipe through the columns; the next one peeks in to show there is more */}
        <div className="mt-4 flex snap-x snap-mandatory items-start gap-4 overflow-x-auto pb-2 lg:grid lg:grid-cols-5 lg:overflow-visible">
          {STAGES.map((stage) => (
            <section
              key={stage}
              aria-labelledby={`stage-${stage}`}
              className="w-[85%] shrink-0 snap-start rounded-xl bg-foreground/[0.03] p-3 sm:w-[45%] lg:w-auto"
            >
              <h2 id={`stage-${stage}`} className="flex items-baseline justify-between text-sm font-medium">
                {STAGE_LABELS[stage]}
                <span className="text-xs font-normal tabular-nums text-foreground/60">
                  {formatCount(stats.stages[stage])}
                </span>
              </h2>

              {stage === "review" && stats.stages.review > 0 && (
                <Link href="/review" className="mt-1 inline-block text-xs underline underline-offset-2">
                  See all {formatCount(stats.stages.review)} on the Review page
                </Link>
              )}

              {byStage[stage].length === 0 && (
                <p className="mt-3 text-xs text-foreground/50">
                  {stats.stages[stage] === 0 ? "None right now" : "None recently"}
                </p>
              )}

              <ul className="mt-3 space-y-2">
                <AnimatePresence initial={false}>
                  {byStage[stage].slice(0, CARDS_PER_COLUMN).map((complaint) => (
                    <ComplaintCard key={complaint.complaint_id} complaint={complaint} onOpen={setOpenId} />
                  ))}
                </AnimatePresence>
              </ul>
            </section>
          ))}
        </div>
      </LayoutGroup>

      {openId && (
        <ComplaintPanel
          // A new panel for each complaint, so nothing from the last one is shown while it loads
          key={openId}
          complaintId={openId}
          progress={open ? stageOf(open) : "unknown"}
          onClose={() => setOpenId(null)}
        />
      )}
    </MotionConfig>
  );
}
