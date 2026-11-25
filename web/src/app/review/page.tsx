import type { Metadata } from "next";
import { connection } from "next/server";
import { Suspense } from "react";

import { Skeleton } from "@/components/skeleton";
import { Unavailable } from "@/components/unavailable";
import { getReviewLabels, getReviewQueue } from "@/lib/data";
import { PAGE_SIZE, pageFrom } from "@/lib/review";

import { ReviewBoard } from "./review-board";

export const metadata: Metadata = {
  title: "Review",
};

export default function ReviewPage({ searchParams }: PageProps<"/review">) {
  return (
    <section>
      <h1 className="text-2xl font-semibold tracking-tight">Review</h1>
      <p className="mt-2 max-w-3xl text-foreground/70">
        Complaints the classifier was unsure about, waiting for a person to confirm or correct them. Anyone can
        read the queue; deciding needs the reviewer password.
      </p>

      <div className="mt-8">
        <Unavailable message="The review queue is currently unavailable.">
          <Suspense fallback={<Skeleton className="h-96" />}>
            <Queue searchParams={searchParams} />
          </Suspense>
        </Unavailable>
      </div>
    </section>
  );
}

// Waits for a request before calling the API, so building the site never needs the API
async function Queue({ searchParams }: Pick<PageProps<"/review">, "searchParams">) {
  await connection();

  const page = pageFrom((await searchParams).page);
  const offset = (page - 1) * PAGE_SIZE;
  const [queue, labels] = await Promise.all([getReviewQueue(PAGE_SIZE, offset), getReviewLabels()]);

  // A new board for each page, so it starts from that page's complaints
  return <ReviewBoard key={page} page={page} initial={queue} labels={labels} />;
}
