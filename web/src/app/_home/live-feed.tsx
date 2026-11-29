"use client";

import { MotionConfig } from "motion/react";
import { useState } from "react";

import type { RecentPage, Stats } from "@/lib/api";
import { newestArrival, progressOf, type RecentFilter } from "@/lib/live";
import { useLiveComplaints } from "@/lib/use-live-complaints";
import { MAX_RECENT_PAGES, RECENT_PAGE_SIZE, useRecentPage } from "@/lib/use-recent-page";
import { useStats } from "@/lib/use-stats";

import { ComplaintPanel } from "./complaint-panel";
import { Pager } from "./pager";
import { PipelineTotals } from "./pipeline-totals";
import { RecentFilters } from "./recent-filters";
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

  const [filter, setFilter] = useState<RecentFilter>("all");
  const [page, setPage] = useState(1);
  // Which way the list slides: 1 to a later page, -1 to an earlier one, 0 for a new filter
  const [direction, setDirection] = useState(0);
  // The spotlight already shows the newest, so the list leaves it out
  const exclude = spotlight?.complaint_id;
  const recent = useRecentPage(
    {
      items: initial.items.filter((complaint) => complaint.complaint_id !== exclude).slice(0, RECENT_PAGE_SIZE),
      total: exclude ? initial.total - 1 : initial.total,
      page: 1,
      show: "all",
    },
    page,
    filter,
    exclude,
  );
  const pages = Math.min(MAX_RECENT_PAGES, Math.max(1, Math.ceil(recent.total / RECENT_PAGE_SIZE)));

  const changeFilter = (next: RecentFilter) => {
    setFilter(next);
    setPage(1);
    setDirection(0);
  };

  const changePage = (next: number) => {
    setDirection(next > page ? 1 : -1);
    setPage(next);
  };

  const [openId, setOpenId] = useState<string | null>(null);
  // A complaint opened from a later page may not be among the live ones, so the page is searched too
  const open = [...complaints, ...recent.items].find((complaint) => complaint.complaint_id === openId);

  return (
    // Animations are skipped for visitors who ask their system for reduced motion
    <MotionConfig reducedMotion="user">
      {spotlight ? (
        <Spotlight complaint={spotlight} onOpen={setOpenId} />
      ) : (
        <p className="text-sm text-foreground/60">No complaints yet. Send one below to start.</p>
      )}

      <div className="mt-6">
        <RecentFilters filter={filter} onChange={changeFilter} />
      </div>

      <div className="mt-3">
        <RecentList
          complaints={recent.items}
          // Keyed by what was loaded, so the slide starts once the new page has arrived
          pageKey={`${recent.show}-${recent.page}`}
          direction={direction}
          empty="None of the earlier complaints match."
          onOpen={setOpenId}
        />
      </div>

      {pages > 1 && (
        <div className="mt-4">
          <Pager page={page} pages={pages} onChange={changePage} />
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
