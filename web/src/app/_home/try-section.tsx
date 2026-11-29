import { connection } from "next/server";

import type { Sample } from "@/lib/api";
import { getSamples } from "@/lib/data";

import { TryIt } from "./try-it";

export function TrySection() {
  return (
    <section id="try" aria-labelledby="try-heading">
      <h2 id="try-heading" className="text-2xl font-semibold tracking-tight">
        Try it
      </h2>
      <p className="mt-2 max-w-3xl text-foreground/70">
        Send a complaint of your own, or a real one from the CFPB database, and follow it through the pipeline.
        Each visitor can send 10 an hour.
      </p>

      <div className="mt-8">
        {/* Not awaited: the form shows straight away and the examples appear once loaded */}
        <TryIt examples={loadExamples()} />
      </div>
    </section>
  );
}

// Waits for a request before calling the API, so building the site never needs the API.
// The form works without the examples, so an unavailable API leaves the list out
async function loadExamples(): Promise<Sample[]> {
  await connection();

  try {
    return await getSamples();
  } catch {
    return [];
  }
}
