"use client";

import { AnimatePresence, MotionConfig } from "motion/react";
import Link from "next/link";
import { useState } from "react";

import { ConnectionStatus } from "@/components/connection-status";
import type { LabelOption, ReviewQueue } from "@/lib/api";
import { formatCount } from "@/lib/format";
import { type DecisionOutcome, PAGE_SIZE } from "@/lib/review";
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
      return "Your sign-in is no longer valid. Sign in again to carry on.";
    case "unavailable":
      return "";
  }
}

type Props = {
  page: number;
  initial: ReviewQueue;
  labels: LabelOption[] | null;
};

export function ReviewBoard({ page, initial, labels }: Props) {
  const session = useSession();
  const { items, total, connection, remove } = useReviewQueue(initial, (page - 1) * PAGE_SIZE);
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const [notice, setNotice] = useState<{ text: string; signedOut: boolean } | null>(null);

  const decided = (complaintId: string, outcome: DecisionOutcome) => {
    if (outcome.kind === "signed-out") {
      saveSession(null);
    } else {
      remove(complaintId);
    }

    setNotice({ text: noticeFor(outcome), signedOut: outcome.kind === "signed-out" });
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

      <div className="mt-4">
        <ConnectionStatus
          connection={connection}
          // While disconnected the queue shown may be out of date and decisions cannot be saved
          detail={connection === "reconnecting" || connection === "offline" ? "the queue may be out of date" : undefined}
        />
      </div>

      <p role="status" className="mt-2 min-h-5 text-sm text-foreground/70">
        {/* Asking the reviewer to sign in again no longer applies once they have */}
        {notice && !(notice.signedOut && session) && notice.text}
      </p>

      <p className="mt-2 text-sm text-foreground/60">
        {total === 0
          ? "Nothing is waiting for review right now."
          : `${formatCount(total)} ${total === 1 ? "complaint is" : "complaints are"} waiting, oldest first.`}
      </p>

      {/* An old link, or deciding the last complaints on a late page, can leave a page empty */}
      {items.length === 0 && total > 0 && (
        <p className="mt-4 text-sm">
          {page > pages ? `There is no page ${page}; the queue has ${pages}.` : "Nothing left on this page."}{" "}
          <Link href={`/review?page=${pages}`} className="underline underline-offset-2">
            Go to page {pages}
          </Link>
        </p>
      )}

      <ul className="mt-4 space-y-4">
        <AnimatePresence initial={false}>
          {items.map((item) => (
            <ReviewCard key={item.complaint_id} item={item} labels={labels} session={session} onDecided={decided} />
          ))}
        </AnimatePresence>
      </ul>

      {pages > 1 && page <= pages && <Pagination page={page} pages={pages} />}
    </MotionConfig>
  );
}

function Pagination({ page, pages }: { page: number; pages: number }) {
  const link = "rounded-md border border-foreground/20 px-3 py-1.5 hover:bg-foreground/5";

  return (
    <nav aria-label="Review queue pages" className="mt-6 flex items-center justify-between gap-4 text-sm">
      {page > 1 ? (
        <Link href={`/review?page=${page - 1}`} className={link}>
          Previous
        </Link>
      ) : (
        <span />
      )}
      <p className="text-foreground/60">
        Page {page} of {pages}
      </p>
      {page < pages ? (
        <Link href={`/review?page=${page + 1}`} className={link}>
          Next
        </Link>
      ) : (
        <span />
      )}
    </nav>
  );
}
