"use client";

import { useEffect, useRef, useState } from "react";

import { ComplaintDetails } from "@/components/complaint-details";
import { api, type Complaint } from "@/lib/api";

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
          {loaded && "complaint" in loaded && <ComplaintDetails complaint={loaded.complaint} />}
        </div>
      </div>
    </dialog>
  );
}
