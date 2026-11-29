"use client";

import { useEffect, useRef, useState } from "react";
import { LuX } from "react-icons/lu";

import { ComplaintDetails } from "@/components/complaint-details";
import { api, type Complaint } from "@/lib/api";

type Props = {
  complaintId: string;
  /** Changes whenever the complaint moves on, so the panel reloads what it shows. */
  progress: string;
  onClose: () => void;
};

type Loaded = { complaint: Complaint } | { failed: true } | null;

/** The full complaint, its classification, summary and timing, in a dialog centred over the page. */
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
      className="m-auto w-[calc(100%-2rem)] max-w-2xl rounded-xl border border-foreground/10 bg-background text-foreground shadow-2xl backdrop:bg-black/50 backdrop:backdrop-blur-sm"
    >
      <div className="flex max-h-[85dvh] flex-col">
        <header className="flex items-center justify-between gap-4 border-b border-foreground/10 px-6 py-3">
          <h2 id="complaint-panel-title" className="font-semibold">
            Complaint
          </h2>
          <button
            type="button"
            onClick={() => dialog.current?.close()}
            aria-label="Close"
            title="Close"
            className="-mr-2 grid size-9 shrink-0 place-items-center rounded-md text-foreground/70 transition-colors hover:bg-foreground/5 hover:text-foreground"
          >
            <LuX className="size-5" />
          </button>
        </header>

        <div className="overflow-y-auto px-6 py-5 text-sm">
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
