"use client";

import { motion } from "motion/react";
import { useState, useTransition } from "react";

import type { LabelOption, ReviewItem } from "@/lib/api";
import { formatPercent } from "@/lib/format";
import { SOURCE_LABELS, URGENCY_STYLES } from "@/lib/labels";
import { decide, type DecisionOutcome, type Session } from "@/lib/review";

// Without a summary, a narrative this short is simply shown whole
const SHORT_NARRATIVE_CHARS = 300;

type Props = {
  item: ReviewItem;
  labels: LabelOption[] | null;
  session: Session | null;
  onDecided: (complaintId: string, outcome: DecisionOutcome) => void;
};

export function ReviewCard({ item, labels, session, onDecided }: Props) {
  const { result, enrichment } = item;

  const [correcting, setCorrecting] = useState(false);
  const [product, setProduct] = useState(result.product);
  const [issue, setIssue] = useState(result.issue);
  const [failed, setFailed] = useState(false);
  const [pending, startTransition] = useTransition();

  const issues = labels?.find((option) => option.product === product)?.issues ?? [];

  const submit = (chosenProduct: string, chosenIssue: string) => {
    if (!session) {
      return;
    }

    startTransition(async () => {
      const outcome = await decide(session, item.complaint_id, chosenProduct, chosenIssue);
      setFailed(outcome.kind === "unavailable");
      if (outcome.kind !== "unavailable") {
        onDecided(item.complaint_id, outcome);
      }
    });
  };

  const chooseProduct = (next: string) => {
    setProduct(next);
    // A new product needs one of its own issues
    setIssue(labels?.find((option) => option.product === next)?.issues[0] ?? "");
  };

  return (
    <motion.li
      // Only where the card sits is animated (cards closing up when one leaves), not its size,
      // so unfolding a long complaint happens at once
      layout="position"
      initial={{ opacity: 0, y: -8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, x: 24 }}
      transition={{ duration: 0.2 }}
      className="rounded-xl border border-foreground/10 p-5 text-sm"
    >
      <p className="text-xs text-foreground/60">
        {[SOURCE_LABELS[item.source] ?? item.source, item.company, item.state].filter(Boolean).join(" · ")}
      </p>

      {/* What a reviewer needs to decide comes first; the original is one click away */}
      {enrichment && (
        <div className="mt-2">
          <p className="flex items-center gap-1.5 text-xs">
            <span aria-hidden className={`size-2 rounded-full ${URGENCY_STYLES[enrichment.urgency].dot}`} />
            {URGENCY_STYLES[enrichment.urgency].label}
          </p>
          <p className="mt-1 text-base leading-relaxed">{enrichment.summary}</p>
        </div>
      )}

      <div className="mt-4">
        <p className="text-xs text-foreground/60">The classifier said ({formatPercent(result.confidence)} confident)</p>
        <p className="mt-1 font-medium">{result.product}</p>
        <p className="text-foreground/70">{result.issue}</p>
      </div>

      <FullComplaint id={item.complaint_id} narrative={item.narrative} summarised={Boolean(enrichment)} />

      {session && !correcting && (
        <div className="mt-4 flex flex-wrap gap-3">
          <button
            type="button"
            disabled={pending}
            onClick={() => submit(result.product, result.issue)}
            className="rounded-md bg-foreground px-4 py-2 font-medium text-background disabled:opacity-50"
          >
            Confirm
          </button>
          <button
            type="button"
            disabled={pending || !labels}
            onClick={() => setCorrecting(true)}
            className="rounded-md border border-foreground/20 px-4 py-2 hover:bg-foreground/5 disabled:opacity-50"
          >
            Correct
          </button>
          {!labels && <p className="self-center text-xs text-foreground/60">Corrections are currently unavailable.</p>}
        </div>
      )}

      {session && correcting && labels && (
        <form
          className="mt-4 grid gap-3 sm:grid-cols-2"
          onSubmit={(event) => {
            event.preventDefault();
            submit(product, issue);
          }}
        >
          <label className="text-xs text-foreground/60">
            Product
            <select
              value={product}
              onChange={(event) => chooseProduct(event.target.value)}
              className="mt-1 block w-full rounded-lg border border-foreground/20 bg-background p-2 text-sm text-foreground"
            >
              {labels.map((option) => (
                <option key={option.product}>{option.product}</option>
              ))}
            </select>
          </label>
          <label className="text-xs text-foreground/60">
            Issue
            <select
              value={issue}
              onChange={(event) => setIssue(event.target.value)}
              className="mt-1 block w-full rounded-lg border border-foreground/20 bg-background p-2 text-sm text-foreground"
            >
              {issues.map((option) => (
                <option key={option}>{option}</option>
              ))}
            </select>
          </label>
          <div className="flex gap-3 sm:col-span-2">
            <button
              type="submit"
              disabled={pending}
              className="rounded-md bg-foreground px-4 py-2 font-medium text-background disabled:opacity-50"
            >
              Save correction
            </button>
            <button
              type="button"
              onClick={() => setCorrecting(false)}
              className="rounded-md px-4 py-2 text-foreground/70 hover:bg-foreground/5"
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      {failed && (
        <p role="alert" className="mt-3 text-sm">
          The decision could not be saved. Try again in a moment.
        </p>
      )}
    </motion.li>
  );
}

type FullComplaintProps = {
  id: string;
  narrative: string;
  /** With a summary above, the original starts hidden; without one, it starts folded to its opening. */
  summarised: boolean;
};

function FullComplaint({ id, narrative, summarised }: FullComplaintProps) {
  const [open, setOpen] = useState(false);

  if (!summarised && narrative.length <= SHORT_NARRATIVE_CHARS) {
    return <p className="mt-4 whitespace-pre-line leading-relaxed">{narrative}</p>;
  }

  const textId = `narrative-${id}`;
  const showText = open || !summarised;

  return (
    <div className="mt-4">
      {showText && (
        <p
          id={textId}
          className={`whitespace-pre-line leading-relaxed ${
            // Folded text fades out over its last lines, which shows there is more
            open
              ? "rounded-lg bg-foreground/[0.03] p-3 text-foreground/80"
              : "line-clamp-4 [mask-image:linear-gradient(to_bottom,black_50%,transparent)]"
          }`}
        >
          {narrative}
        </p>
      )}

      <button
        type="button"
        aria-expanded={open}
        aria-controls={showText ? textId : undefined}
        onClick={() => setOpen(!open)}
        className="mt-2 inline-flex items-center gap-1.5 rounded-md px-2 py-1 -ml-2 text-sm font-medium hover:bg-foreground/5"
      >
        <svg
          aria-hidden
          viewBox="0 0 16 16"
          className={`size-4 transition-transform duration-150 ${open ? "rotate-180" : ""}`}
          fill="none"
          stroke="currentColor"
          strokeWidth={1.5}
        >
          <path d="m4 6 4 4 4-4" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        {open ? "Hide the full complaint" : "Read the full complaint"}
      </button>
    </div>
  );
}
