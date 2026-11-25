"use client";

import { AnimatePresence, MotionConfig } from "motion/react";
import { useState } from "react";

import type { LabelOption, ReviewItem } from "@/lib/api";
import { type DecisionOutcome, QUEUE_LIMIT } from "@/lib/review";
import { useReviewQueue } from "@/lib/use-review-queue";
import { saveSession, useSession } from "@/lib/use-session";

import { ReviewCard } from "./review-card";
import { SignInForm } from "./sign-in-form";

function noticeFor(outcome: DecisionOutcome): string {
  switch (outcome.kind) {
    case "saved":
      return outcome.action === "corrected" ? "Correction saved." : "Confirmed.";
    case "gone":
      return "Someone else decided that complaint first.";
    case "signed-out":
      return "Your sign-in has expired. Sign in again to carry on.";
    case "unavailable":
      return "";
  }
}

type Props = {
  initial: ReviewItem[];
  labels: LabelOption[] | null;
};

export function ReviewBoard({ initial, labels }: Props) {
  const session = useSession();
  const { items, remove } = useReviewQueue(initial);
  const [notice, setNotice] = useState("");

  const decided = (complaintId: string, outcome: DecisionOutcome) => {
    if (outcome.kind === "signed-out") {
      saveSession(null);
    } else {
      remove(complaintId);
    }

    setNotice(noticeFor(outcome));
  };

  return (
    <MotionConfig reducedMotion="user">
      {session ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-foreground/[0.03] p-4 text-sm">
          <p>Signed in as the demo reviewer. Confirm or correct each complaint below.</p>
          <button
            type="button"
            onClick={() => saveSession(null)}
            className="rounded-md px-3 py-1.5 text-foreground/70 hover:bg-foreground/5"
          >
            Sign out
          </button>
        </div>
      ) : (
        <SignInForm />
      )}

      <p role="status" className="mt-4 min-h-5 text-sm text-foreground/70">
        {notice}
      </p>

      <p className="mt-2 text-sm text-foreground/60">
        {items.length === 0
          ? "Nothing is waiting for review right now."
          : items.length >= QUEUE_LIMIT
            ? `Showing the ${QUEUE_LIMIT} complaints that have waited longest.`
            : `${items.length} ${items.length === 1 ? "complaint is" : "complaints are"} waiting, oldest first.`}
      </p>

      <ul className="mt-4 space-y-4">
        <AnimatePresence initial={false}>
          {items.map((item) => (
            <ReviewCard key={item.complaint_id} item={item} labels={labels} session={session} onDecided={decided} />
          ))}
        </AnimatePresence>
      </ul>
    </MotionConfig>
  );
}
