"use client";

import { useEffect, useRef, useState } from "react";

import { api, type Complaint } from "@/lib/api";
import { formatDuration, formatPercent } from "@/lib/format";
import { SOURCE_LABELS, URGENCY_STYLES } from "@/lib/labels";
import { timelineSteps } from "@/lib/timeline";

const time = new Intl.DateTimeFormat(undefined, { timeStyle: "medium" });

type Props = {
  complaintId: string;
  /** Changes whenever the complaint moves on, so the panel reloads what it shows. */
  progress: string;
  onClose: () => void;
};

type Loaded = { complaint: Complaint } | { failed: true } | null;

/** The full complaint, its classification, summary and timing, in a panel over the page. */
export function ComplaintPanel({ complaintId, progress, onClose }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [loaded, setLoaded] = useState<Loaded>(null);

  // A modal dialog keeps focus inside it and closes on Escape by itself
  useEffect(() => {
    dialog.current?.showModal();
  }, []);

  useEffect(() => {
    let current = true;

    api
      .GET("/complaints/{complaint_id}", { params: { path: { complaint_id: complaintId } } })
      .then(({ data }) => current && setLoaded(data ? { complaint: data } : { failed: true }))
      .catch(() => current && setLoaded({ failed: true }));

    // A reply for an earlier request must not overwrite a newer one
    return () => {
      current = false;
    };
  }, [complaintId, progress]);

  return (
    <dialog
      ref={dialog}
      onClose={onClose}
      // A click on the dimmed backdrop lands on the dialog element itself
      onClick={(event) => event.target === dialog.current && dialog.current.close()}
      aria-labelledby="complaint-panel-title"
      className="m-0 ml-auto h-dvh max-h-dvh w-full max-w-none bg-background text-foreground shadow-xl backdrop:bg-black/50 sm:max-w-md"
    >
      <div className="flex h-full flex-col">
        <header className="flex items-start justify-between gap-4 border-b border-foreground/10 p-5">
          <div>
            <h2 id="complaint-panel-title" className="font-semibold">
              Complaint
            </h2>
            <p className="font-mono text-xs text-foreground/60">{complaintId}</p>
          </div>
          <button
            type="button"
            onClick={() => dialog.current?.close()}
            className="rounded-md px-2 py-1 text-sm text-foreground/70 hover:bg-foreground/5"
          >
            Close
          </button>
        </header>

        <div className="flex-1 overflow-y-auto p-5 text-sm">
          {loaded === null && <p className="text-foreground/60">Loading…</p>}
          {loaded && "failed" in loaded && (
            <p className="text-foreground/60">This complaint could not be loaded. Try again in a moment.</p>
          )}
          {loaded && "complaint" in loaded && <Details complaint={loaded.complaint} />}
        </div>
      </div>
    </dialog>
  );
}

function Details({ complaint }: { complaint: Complaint }) {
  const { result, enrichment } = complaint;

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

      <section aria-labelledby="classification-heading">
        <h3 id="classification-heading" className="font-medium">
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

      <section aria-labelledby="summary-heading">
        <h3 id="summary-heading" className="font-medium">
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

      <section aria-labelledby="timeline-heading">
        <h3 id="timeline-heading" className="font-medium">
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
