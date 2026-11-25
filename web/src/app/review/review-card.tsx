"use client";

import { motion } from "motion/react";
import { useState, useTransition } from "react";

import type { LabelOption, ReviewItem } from "@/lib/api";
import { formatPercent } from "@/lib/format";
import { SOURCE_LABELS, URGENCY_STYLES } from "@/lib/labels";
import { decide, type DecisionOutcome, type Session } from "@/lib/review";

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
      layout
      initial={{ opacity: 0, y: -8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, x: 24 }}
      className="rounded-xl border border-foreground/10 p-5 text-sm"
    >
      <p className="text-xs text-foreground/60">
        {[SOURCE_LABELS[item.source] ?? item.source, item.company, item.state].filter(Boolean).join(" · ")}
      </p>
      <p className="mt-2 whitespace-pre-line leading-relaxed">{item.narrative}</p>

      <div className="mt-4 grid gap-4 sm:grid-cols-2">
        <div>
          <p className="text-xs text-foreground/60">The classifier said ({formatPercent(result.confidence)} confident)</p>
          <p className="mt-1 font-medium">{result.product}</p>
          <p className="text-foreground/70">{result.issue}</p>
        </div>
        {enrichment && (
          <div>
            <p className="flex items-center gap-1.5 text-xs">
              <span aria-hidden className={`size-2 rounded-full ${URGENCY_STYLES[enrichment.urgency].dot}`} />
              {URGENCY_STYLES[enrichment.urgency].label}
            </p>
            <p className="mt-1 text-foreground/70">{enrichment.summary}</p>
          </div>
        )}
      </div>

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
