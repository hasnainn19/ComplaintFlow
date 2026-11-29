"use client";

import { AnimatePresence, motion } from "motion/react";

import { ReceivedTime } from "@/components/received-time";
import { UrgencyLabel } from "@/components/urgency-label";
import type { RecentComplaint } from "@/lib/api";
import { formatPercent } from "@/lib/format";
import { outcomeOf } from "@/lib/live";

import { OutcomeBadge } from "./outcome-badge";

type Props = {
  complaints: RecentComplaint[];
  /** Shown when there are no complaints to list. */
  empty: string;
  onOpen: (complaintId: string) => void;
};

// One column layout for the header and every row on wide screens
const COLUMNS = "md:grid md:grid-cols-[6.5rem_minmax(0,1fr)_6rem_9rem_10.5rem] md:items-center md:gap-4";

/** Earlier complaints as compact rows, most recently active first. */
export function RecentList({ complaints, empty, onOpen }: Props) {
  if (complaints.length === 0) {
    return <p className="text-sm text-foreground/60">{empty}</p>;
  }

  return (
    <div className="text-sm">
      <div aria-hidden className={`hidden border-b border-foreground/10 px-3 pb-2 text-xs text-foreground/50 ${COLUMNS}`}>
        <span>Received</span>
        <span>Classification</span>
        <span>Confidence</span>
        <span>Urgency</span>
        <span>Status</span>
      </div>

      <ol className="divide-y divide-foreground/10">
        <AnimatePresence initial={false}>
          {complaints.map((complaint) => (
            <motion.li
              key={complaint.complaint_id}
              layout="position"
              initial={{ opacity: 0, y: -6 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.25 }}
            >
              <Row complaint={complaint} onOpen={onOpen} />
            </motion.li>
          ))}
        </AnimatePresence>
      </ol>
    </div>
  );
}

function Row({ complaint, onOpen }: { complaint: RecentComplaint; onOpen: Props["onOpen"] }) {
  const { result, enrichment } = complaint;
  const outcome = outcomeOf(complaint);

  return (
    // On narrow screens the time, urgency and status share a line above the classification;
    // on wide screens each group dissolves into the grid and its parts take their column's order
    <button
      type="button"
      onClick={() => onOpen(complaint.complaint_id)}
      className={`block w-full space-y-1 px-3 py-3 text-left transition-colors hover:bg-foreground/[0.03] focus-visible:outline-2 focus-visible:outline-foreground/40 md:space-y-0 ${COLUMNS}`}
    >
      <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-foreground/60 md:contents">
        <span className="tabular-nums md:order-1 md:text-sm">
          <ReceivedTime at={complaint.received_at} />
        </span>
        <span className="md:order-4">
          {enrichment ? <UrgencyLabel urgency={enrichment.urgency} className="text-foreground/70" /> : "–"}
        </span>
        <span className="md:order-5">
          {/* Most complaints end here, so narrow screens leave it out to keep each row short */}
          {outcome === "decided" ? (
            <span className="hidden text-xs text-foreground/50 md:inline">Decided automatically</span>
          ) : (
            <OutcomeBadge outcome={outcome} />
          )}
        </span>
      </span>

      <span className="flex min-w-0 items-baseline gap-2 md:contents">
        <span className="min-w-0 truncate md:order-2" title={result ? `${result.product} · ${result.issue}` : undefined}>
          {result ? (
            <>
              <span className="font-medium">{result.product}</span>
              <span className="text-foreground/70"> · {result.issue}</span>
            </>
          ) : (
            <span className="text-foreground/60">Classifying…</span>
          )}
        </span>
        <span className="shrink-0 text-xs text-foreground/60 tabular-nums md:order-3 md:text-sm">
          {result ? formatPercent(result.confidence) : ""}
        </span>
      </span>
    </button>
  );
}
