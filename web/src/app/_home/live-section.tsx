import { connection } from "next/server";
import { Suspense } from "react";

import { Skeleton } from "@/components/skeleton";
import { Unavailable } from "@/components/unavailable";
import { getRecentComplaints, getStats } from "@/lib/data";

import { LiveFeed } from "./live-feed";

export function LiveSection() {
  return (
    <section id="live" aria-labelledby="live-heading" className="scroll-mt-20">
      <h2 id="live-heading" className="text-2xl font-semibold tracking-tight">
        Live pipeline
      </h2>
      <p className="mt-2 text-foreground/70">
        Complaints moving through the pipeline as they arrive: classified, summarised, and sent to a
        person when the classifier is unsure.
      </p>

      <div className="mt-8">
        <Unavailable message="The live pipeline is currently unavailable.">
          <Suspense fallback={<Skeleton className="h-96" />}>
            <Feed />
          </Suspense>
        </Unavailable>
      </div>
    </section>
  );
}

// Waits for a request before calling the API, so building the site never needs the API
async function Feed() {
  await connection();

  const [complaints, stats] = await Promise.all([getRecentComplaints(), getStats()]);

  return <LiveFeed initial={complaints} initialStats={stats} />;
}
