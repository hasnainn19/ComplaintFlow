import { connection } from "next/server";
import { Suspense } from "react";

import { Skeleton } from "@/components/skeleton";
import { Unavailable } from "@/components/unavailable";
import type { ThresholdRow } from "@/lib/api";
import { getEvalSummary } from "@/lib/data";
import { formatPercent } from "@/lib/format";
import { oneIn, rowAt } from "@/lib/threshold";

import { ApproachTable } from "./approach-table";
import { ConfusionMatrix, ConfusionNotes } from "./confusion-matrix";
import { ThresholdChart } from "./threshold-chart";

export function EvaluationsSection() {
  return (
    <section id="evaluations" aria-labelledby="evaluations-heading">
      <header>
        <h2 id="evaluations-heading" className="text-2xl font-semibold tracking-tight">
          Model evaluations
        </h2>
        <p className="mt-2 max-w-3xl text-foreground/70">
          How the classifier compares with the other approaches tried, where it goes wrong, and how the
          confidence threshold was chosen.
        </p>
      </header>

      <section aria-labelledby="approaches-heading" className="mt-8">
        <h3 id="approaches-heading" className="text-lg font-semibold">
          Approaches compared
        </h3>
        <p className="mt-1 max-w-3xl text-sm text-foreground/70">
          Each approach chose a product and an issue for complaints from a separate test set, withheld for
          evaluation.
        </p>

        <div className="mt-4">
          <Unavailable message="The evaluation results are currently unavailable.">
            <Suspense fallback={<Skeleton className="h-64" />}>
              <Approaches />
            </Suspense>
          </Unavailable>
        </div>
      </section>

      <section aria-labelledby="confusion-heading" className="mt-10">
        <h3 id="confusion-heading" className="text-lg font-semibold">
          Confusion matrix
        </h3>
        <p className="mt-1 max-w-3xl text-sm text-foreground/70">
          The classifier&apos;s product answers on the test set. Each row is a true product and each column the
          product the classifier chose, so the diagonal holds the correct answers and every other cell is a
          mistake. Darker cells hold a larger share of their row.
        </p>

        <div className="mt-4">
          <Unavailable message="The confusion matrix is currently unavailable.">
            <Suspense fallback={<Skeleton className="h-96" />}>
              <Confusion />
            </Suspense>
          </Unavailable>
        </div>
      </section>

      <section aria-labelledby="threshold-heading" className="mt-10">
        <h3 id="threshold-heading" className="text-lg font-semibold">
          Choosing the confidence threshold
        </h3>
        <p className="mt-1 max-w-3xl text-sm text-foreground/70">
          Answers below the threshold go to a person instead of being decided automatically. Raising it makes
          the answers decided automatically more accurate but sends more complaints to review, so choosing it is
          a trade-off between accuracy and how much a person has to check. It is chosen on the validation set,
          so the test set stays untouched for the scores above.
        </p>

        <div className="mt-4">
          <Unavailable message="The threshold results are currently unavailable.">
            <Suspense fallback={<Skeleton className="h-[340px]" />}>
              <Threshold />
            </Suspense>
          </Unavailable>
        </div>
      </section>
    </section>
  );
}

// Each section waits for a request before calling the API, so building the site never needs the API

async function Approaches() {
  await connection();
  const summary = await getEvalSummary();
  const sampleSize = summary.approaches[0]?.sample_size;

  return (
    <>
      <ApproachTable approaches={summary.approaches} />
      {sampleSize && (
        <p className="mt-2 text-xs text-foreground/60">
          Scored on {sampleSize.toLocaleString("en-US")} complaints. Times are per complaint; the classifier runs
          on a CPU.
        </p>
      )}
    </>
  );
}

async function Confusion() {
  await connection();
  const { product_confusion: confusion } = await getEvalSummary();

  if (!confusion) {
    return <p className="text-sm text-foreground/60">No confusion matrix has been saved yet.</p>;
  }

  return (
    <>
      <ConfusionMatrix labels={confusion.labels} matrix={confusion.matrix} />
      <ConfusionNotes labels={confusion.labels} matrix={confusion.matrix} />
    </>
  );
}

async function Threshold() {
  await connection();
  const { confidence_threshold: sweep } = await getEvalSummary();

  if (!sweep) {
    return <p className="text-sm text-foreground/60">No threshold sweep has been saved yet.</p>;
  }

  const current = rowAt(sweep.rows, sweep.current_threshold);

  return (
    <>
      {current && <ThresholdChoice row={current} />}

      <ThresholdChart rows={sweep.rows} currentThreshold={sweep.current_threshold} />

      <details className="mt-4 text-sm">
        <summary className="cursor-pointer text-foreground/70">Show as a table</summary>
        <div className="mt-3 overflow-x-auto">
          <table className="w-full min-w-[32rem] text-right tabular-nums">
            <thead className="text-foreground/60">
              <tr>
                <th scope="col" className="py-1.5 pr-4 text-left font-medium">
                  Threshold
                </th>
                <th scope="col" className="py-1.5 pr-4 font-medium">
                  Sent to review
                </th>
                <th scope="col" className="py-1.5 pr-4 font-medium">
                  Product accuracy kept
                </th>
                <th scope="col" className="py-1.5 font-medium">
                  Issue accuracy kept
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-foreground/10">
              {sweep.rows.map((row) => (
                <tr key={row.threshold}>
                  <th scope="row" className="py-1.5 pr-4 text-left font-normal">
                    {row.threshold.toFixed(2)}
                    {row.threshold === sweep.current_threshold && " (in use)"}
                  </th>
                  <td className="py-1.5 pr-4">{formatPercent(row.review_rate)}</td>
                  <td className="py-1.5 pr-4">{formatPercent(row.kept_product_accuracy)}</td>
                  <td className="py-1.5">{formatPercent(row.kept_issue_accuracy)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </>
  );
}

function ThresholdChoice({ row }: { row: ThresholdRow }) {
  const reviewed = oneIn(row.review_rate);

  return (
    <p className="mb-4 max-w-3xl text-sm">
      The threshold is set to <strong>{row.threshold.toFixed(2)}</strong>
      {reviewed && (
        <>
          , which sends about <strong>1 complaint in {reviewed}</strong> to review: a queue one person can keep up
          with
        </>
      )}
      .
      {row.reviewed_issue_accuracy !== null && (
        <>
          {" "}
          Only {formatPercent(row.reviewed_issue_accuracy)} of the answers sent there had the right issue, so
          reviewers mostly fix real mistakes.
        </>
      )}
    </p>
  );
}
