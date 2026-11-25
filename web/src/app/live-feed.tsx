"use client";

import { AnimatePresence, LayoutGroup, MotionConfig } from "motion/react";
import Link from "next/link";
import { type CSSProperties, useState } from "react";

import { ConnectionStatus } from "@/components/connection-status";
import type { RecentComplaint, Stats } from "@/lib/api";
import { formatCount } from "@/lib/format";
import { type LiveEvent, type Stage, STAGES, stageOf } from "@/lib/live";
import { useLiveComplaints } from "@/lib/use-live-complaints";
import { useSnapPager } from "@/lib/use-snap-pager";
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
  const { scrollerRef, active, height, show } = useSnapPager();

  const [openId, setOpenId] = useState<string | null>(null);
  const open = complaints.find((complaint) => complaint.complaint_id === openId);

  const byStage = Object.fromEntries(
    STAGES.map((stage) => [stage, complaints.filter((complaint) => stageOf(complaint) === stage)]),
  ) as Record<Stage, RecentComplaint[]>;

  return (
    // Animations are skipped for visitors who ask their system for reduced motion
    <MotionConfig reducedMotion="user">
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <ConnectionStatus connection={connection} />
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

      {/* Narrower screens show one stage at a time and swipe between them */}
      <div className="mt-4 flex justify-center gap-1 lg:hidden">
        {STAGES.map((stage, index) => (
          <button
            key={stage}
            type="button"
            aria-label={`Show ${STAGE_LABELS[stage]}`}
            aria-current={index === active ? "true" : undefined}
            onClick={() => show(index)}
            className="flex size-6 items-center justify-center"
          >
            <span
              aria-hidden
              className={`h-1.5 rounded-full transition-all ${index === active ? "w-4 bg-foreground/70" : "w-1.5 bg-foreground/25"}`}
            />
          </button>
        ))}
      </div>

      <LayoutGroup>
        {/* As tall as the stage being shown, so a short stage leaves no gap below it */}
        <div
          ref={scrollerRef}
          style={{ "--page-height": height ? `${height}px` : "auto" } as CSSProperties}
          className="mt-2 flex h-(--page-height) snap-x snap-mandatory items-start gap-4 overflow-x-auto overflow-y-hidden transition-[height] duration-200 [scrollbar-width:none] motion-safe:scroll-smooth motion-reduce:transition-none lg:mt-4 lg:grid lg:h-auto lg:grid-cols-5 lg:overflow-visible"
        >
          {STAGES.map((stage) => (
            <section
              key={stage}
              aria-labelledby={`stage-${stage}`}
              className="w-full shrink-0 snap-start snap-always rounded-xl bg-foreground/[0.03] p-3 lg:w-auto"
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
