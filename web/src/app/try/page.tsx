import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Try it",
};

export default function TryPage() {
  return (
    <section>
      <h1 className="text-2xl font-semibold tracking-tight">Try it</h1>
      <p className="mt-2 text-foreground/70">
        Send a complaint of your own and follow it through the pipeline.
      </p>
    </section>
  );
}
