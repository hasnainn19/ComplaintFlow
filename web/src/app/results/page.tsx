import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Results",
};

export default function ResultsPage() {
  return (
    <section>
      <h1 className="text-2xl font-semibold tracking-tight">Results</h1>
      <p className="mt-2 text-foreground/70">
        How the classifier compares with the other approaches tried, and how the confidence
        threshold was chosen.
      </p>
    </section>
  );
}
