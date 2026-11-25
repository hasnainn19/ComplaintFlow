import type { Metadata } from "next";
import { connection } from "next/server";
import { Suspense } from "react";

import { Skeleton } from "@/components/skeleton";
import { Unavailable } from "@/components/unavailable";
import { getReviewLabels, getReviewQueue } from "@/lib/data";
import { QUEUE_LIMIT } from "@/lib/review";

import { ReviewBoard } from "./review-board";

export const metadata: Metadata = {
  title: "Review",
};

export default function ReviewPage() {
  return (
    <section>
      <h1 className="text-2xl font-semibold tracking-tight">Review</h1>
      <p className="mt-2 max-w-3xl text-foreground/70">
        Complaints the classifier was unsure about, waiting for a person to confirm or correct them. Anyone can
        read the queue; deciding needs the reviewer password.
      </p>

      <div className="mt-8">
        <Unavailable what="The review queue and its choices">
          <Suspense fallback={<Skeleton className="h-96" />}>
            <Queue />
          </Suspense>
        </Unavailable>
      </div>
    </section>
  );
}

// Waits for a request before calling the API, so building the site never needs the API
async function Queue() {
  await connection();
  const [items, labels] = await Promise.all([getReviewQueue(QUEUE_LIMIT), getReviewLabels()]);

  return <ReviewBoard initial={items} labels={labels} />;
}
