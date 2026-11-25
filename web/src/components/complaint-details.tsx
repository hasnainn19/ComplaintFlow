"use client";

import { useId } from "react";

import type { Complaint } from "@/lib/api";
import { formatDuration, formatPercent } from "@/lib/format";
import { SOURCE_LABELS, URGENCY_STYLES } from "@/lib/labels";
import { timelineSteps } from "@/lib/timeline";

// Shown only after a visitor acts, so it renders in the browser and times are in their own time zone
const time = new Intl.DateTimeFormat(undefined, { timeStyle: "medium" });

/** A complaint in full: its text, classification, summary and how long each step took. */
export function ComplaintDetails({ complaint }: { complaint: Complaint }) {
  const { result, enrichment } = complaint;

  // Unique heading ids, in case a page shows more than one complaint
  const id = useId();

  return (
    <div className="space-y-6">
      <section>
        <p className="text-xs text-foreground/60">
          {[SOURCE_LABELS[complaint.source] ?? complaint.source, complaint.company, complaint.state]
            .filter(Boolean)
            .join(" · ")}
        </p>
        <p className="mt-2 whitespace-pre-line leading-relaxed">{complaint.narrative}</p>
      </section>

      <section aria-labelledby={`${id}-classification`}>
        <h3 id={`${id}-classification`} className="font-medium">
          Classification
        </h3>
        {result ? (
          <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
            <dt className="text-foreground/60">Product</dt>
            <dd>{result.product}</dd>
            <dt className="text-foreground/60">Issue</dt>
            <dd>{result.issue}</dd>
            <dt className="text-foreground/60">Confidence</dt>
            <dd>{formatPercent(result.confidence)}</dd>
            <dt className="text-foreground/60">Decided by</dt>
            <dd>
              {result.decided_by === "human"
                ? "A person"
                : complaint.status === "needs_review"
                  ? "Waiting for a person (the classifier was unsure)"
                  : "The classifier"}
            </dd>
          </dl>
        ) : (
          <p className="mt-2 text-foreground/60">Not classified yet.</p>
        )}
      </section>

      <section aria-labelledby={`${id}-summary`}>
        <h3 id={`${id}-summary`} className="font-medium">
          Summary
        </h3>
        {enrichment ? (
          <>
            <p className="mt-2">{enrichment.summary}</p>
            <p className="mt-3 flex items-center gap-1.5 text-xs font-medium">
              <span aria-hidden className={`size-2 rounded-full ${URGENCY_STYLES[enrichment.urgency].dot}`} />
              {URGENCY_STYLES[enrichment.urgency].label}
            </p>
            <p className="mt-1 text-foreground/70">{enrichment.urgency_reason}</p>
          </>
        ) : (
          <p className="mt-2 text-foreground/60">No summary yet.</p>
        )}
      </section>

      <section aria-labelledby={`${id}-timeline`}>
        <h3 id={`${id}-timeline`} className="font-medium">
          Timeline
        </h3>
        <ol className="mt-2 space-y-2 border-l border-foreground/15 pl-4">
          {timelineSteps(complaint).map((step) => (
            <li key={step.label} className={step.at ? undefined : "text-foreground/50"}>
              <span className="font-medium">{step.label}</span>{" "}
              {step.at === null ? (
                "waiting"
              ) : (
                <span className="text-foreground/70">
                  at {time.format(new Date(step.at))}
                  {step.afterArrivalMs ? `, ${formatDuration(step.afterArrivalMs)} after arrival` : ""}
                </span>
              )}
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
