"use client";

import { AnimatePresence } from "motion/react";

import type { RecentComplaint } from "@/lib/api";

import { FeedRow } from "./feed-row";

type Props = {
  complaints: RecentComplaint[];
  /** Shown when there are no complaints to list. */
  empty: string;
  onOpen: (complaintId: string) => void;
};

/** The most recently active complaints, newest first, each filled in as it moves on. */
export function ComplaintFeed({ complaints, empty, onOpen }: Props) {
  if (complaints.length === 0) {
    return <p className="text-sm text-foreground/60">{empty}</p>;
  }

  return (
    <ol className="space-y-3">
      <AnimatePresence initial={false}>
        {complaints.map((complaint) => (
          <FeedRow key={complaint.complaint_id} complaint={complaint} onOpen={onOpen} />
        ))}
      </AnimatePresence>
    </ol>
  );
}
