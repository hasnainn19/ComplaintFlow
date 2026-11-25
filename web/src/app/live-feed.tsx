"use client";

import type { RecentComplaint } from "@/lib/api";
import { type Connection, useLiveComplaints } from "@/lib/use-live-complaints";

const CONNECTION_LABELS: Record<Connection, string> = {
  connecting: "Connecting",
  live: "Live",
  reconnecting: "Reconnecting",
  offline: "Offline",
};

const STATUS_LABELS: Record<RecentComplaint["status"], string> = {
  queued: "Queued",
  done: "Classified",
  needs_review: "Sent to review",
};

export function LiveFeed({ initial }: { initial: RecentComplaint[] }) {
  const { complaints, connection } = useLiveComplaints(initial);

  return (
    <div>
      <p className="text-sm text-foreground/60" role="status">
        {CONNECTION_LABELS[connection]}
      </p>

      <ul className="mt-4 divide-y divide-foreground/10 text-sm">
        {complaints.map((complaint) => (
          <li key={complaint.complaint_id} className="flex flex-wrap gap-x-4 py-2">
            <span className="font-mono text-foreground/60">{complaint.complaint_id.slice(0, 16)}</span>
            <span>{STATUS_LABELS[complaint.status]}</span>
            {complaint.result && (
              <span>
                {complaint.result.product} · {complaint.result.issue}
              </span>
            )}
            {complaint.enrichment && <span>Urgency: {complaint.enrichment.urgency}</span>}
          </li>
        ))}
      </ul>
    </div>
  );
}
