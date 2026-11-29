"use client";

import { MotionConfig } from "motion/react";
import { useState } from "react";

import type { RecentPage, Stats } from "@/lib/api";
import { type FeedFilter, newestArrival, progressOf } from "@/lib/live";
import { useLiveComplaints } from "@/lib/use-live-complaints";
import { MAX_RECENT_PAGES, RECENT_PAGE_SIZE, useRecentPage } from "@/lib/use-recent-page";
import { useStats } from "@/lib/use-stats";

import { ComplaintPanel } from "./complaint-panel";
import { FeedFilters } from "./feed-filters";
import { Pager } from "./pager";
import { PipelineTotals } from "./pipeline-totals";
import { RecentList } from "./recent-list";
import { Spotlight } from "./spotlight";

type Props = {
  initial: RecentPage;
  initialStats: Stats;
};

export function LiveFeed({ initial, initialStats }: Props) {
  const { stats, refreshSoon } = useStats(initialStats);

  // Every step changes a count, so the totals refresh after each event
  const complaints = useLiveComplaints(initial.items, refreshSoon);
  const spotlight = newestArrival(complaints);

  const [filter, setFilter] = useState<FeedFilter>("all");
  const [page, setPage] = useState(1);
  const recent = useRecentPage(
    { items: initial.items.slice(0, RECENT_PAGE_SIZE), total: initial.total },
    page,
    filter,
  );
  const pages = Math.min(MAX_RECENT_PAGES, Math.max(1, Math.ceil(recent.total / RECENT_PAGE_SIZE)));

  // The spotlight already shows the newest, so the list leaves it out
  const shown = recent.items.filter((complaint) => complaint.complaint_id !== spotlight?.complaint_id);

  const changeFilter = (next: FeedFilter) => {
    setFilter(next);
    setPage(1);
  };

  const [openId, setOpenId] = useState<string | null>(null);
  const open = complaints.find((complaint) => complaint.complaint_id === openId);

  return (
    // Animations are skipped for visitors who ask their system for reduced motion
    <MotionConfig reducedMotion="user">
      {spotlight ? (
        <Spotlight complaint={spotlight} onOpen={setOpenId} />
      ) : (
        <p className="text-sm text-foreground/60">No complaints yet. Send one below to start.</p>
      )}

      <div className="mt-6">
        <FeedFilters filter={filter} onChange={changeFilter} />
      </div>

      <div className="mt-3">
        <RecentList complaints={shown} empty="None of the earlier complaints match." onOpen={setOpenId} />
      </div>

      {pages > 1 && (
        <div className="mt-4">
          <Pager page={page} pages={pages} onChange={setPage} />
        </div>
      )}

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
