import type { Metadata } from "next";

import { TryIt } from "./try-it";

export const metadata: Metadata = {
  title: "Try it",
};

export default function TryPage() {
  return (
    <section>
      <h1 className="text-2xl font-semibold tracking-tight">Try it</h1>
      <p className="mt-2 max-w-3xl text-foreground/70">
        Send a complaint of your own, or a real one from the CFPB database, and follow it through the pipeline.
        Each visitor can send 10 an hour.
      </p>

      <div className="mt-8">
        <TryIt />
      </div>
    </section>
  );
}
