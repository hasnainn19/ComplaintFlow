import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Review",
};

export default function ReviewPage() {
  return (
    <section>
      <h1 className="text-2xl font-semibold tracking-tight">Review</h1>
      <p className="mt-2 text-foreground/70">
        Complaints the classifier was unsure about, waiting for a person to confirm or correct
        them.
      </p>
    </section>
  );
}
