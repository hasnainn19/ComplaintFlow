"use client";

import { MotionConfig } from "motion/react";
import { useState } from "react";

import type { RecentComplaint, Stats } from "@/lib/api";
import { type FeedFilter, type LiveEvent, matchesFilter, progressOf } from "@/lib/live";
import { useLiveComplaints } from "@/lib/use-live-complaints";
import { useStats } from "@/lib/use-stats";

import { ComplaintFeed } from "./complaint-feed";
import { ComplaintPanel } from "./complaint-panel";
import { FeedFilters } from "./feed-filters";
import { EVENT_EDGES, type EdgeId, PipelineDiagram } from "./pipeline-diagram";
import { PipelineTotals } from "./pipeline-totals";

// Keeps the feed short enough to take in at a glance
const FEED_SIZE = 8;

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

  const complaints = useLiveComplaints(initial, showEvent);

  const [filter, setFilter] = useState<FeedFilter>("all");
  const shown = complaints.filter((complaint) => matchesFilter(complaint, filter)).slice(0, FEED_SIZE);
  const empty = filter === "all" ? "No complaints yet. Send one below to start." : "None of the latest complaints match.";

  const [openId, setOpenId] = useState<string | null>(null);
  const open = complaints.find((complaint) => complaint.complaint_id === openId);

  return (
    // Animations are skipped for visitors who ask their system for reduced motion
    <MotionConfig reducedMotion="user">
      {/* The diagram needs room; narrow screens get its counts from the totals below the feed */}
      <div className="hidden md:block">
        <PipelineDiagram stats={stats} pulses={pulses} />
      </div>

      <h3 className="mt-10 text-lg font-semibold">Latest complaints</h3>
      <p className="mt-1 text-sm text-foreground/70">
        The {FEED_SIZE} most recently active, filled in as each one moves through the pipeline. Select one for its full
        text and timings.
      </p>

      <div className="mt-4">
        <FeedFilters filter={filter} onChange={setFilter} />
      </div>

      <div className="mt-4">
        <ComplaintFeed complaints={shown} empty={empty} onOpen={setOpenId} />
      </div>

      <h3 className="mt-10 text-lg font-semibold">Pipeline so far</h3>
      <p className="mt-1 text-sm text-foreground/70">
        Every complaint the live pipeline has handled, including the demo feed. Today means since midnight UTC, when
        the daily LLM limit resets.
      </p>

      <div className="mt-4">
        <PipelineTotals stats={stats} />
      </div>

      {openId && (
        <ComplaintPanel
          // A new panel for each complaint, so nothing from the last one is shown while it loads
          key={openId}
          complaintId={openId}
          progress={open ? progressOf(open) : "unknown"}
          onClose={() => setOpenId(null)}
        />
      )}
    </MotionConfig>
  );
}
