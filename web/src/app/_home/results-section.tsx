import { connection } from "next/server";
import { Suspense } from "react";

import { Skeleton } from "@/components/skeleton";
import { Unavailable } from "@/components/unavailable";
import { getEvalSummary, getStats } from "@/lib/data";
import { formatPercent } from "@/lib/format";

import { ApproachTable } from "./approach-table";
import { PipelineTotals } from "./pipeline-totals";
import { ThresholdChart } from "./threshold-chart";

export function ResultsSection() {
  return (
    <section id="results" aria-labelledby="results-heading" className="scroll-mt-20 space-y-14">
      <header>
        <h2 id="results-heading" className="text-2xl font-semibold tracking-tight">
          Results
        </h2>
        <p className="mt-2 max-w-3xl text-foreground/70">
          How the classifier compares with the other approaches tried, how the confidence threshold was
          chosen, and what the pipeline has handled so far.
        </p>
      </header>

      <section aria-labelledby="approaches-heading">
        <h3 id="approaches-heading" className="text-lg font-semibold">
          Approaches compared
        </h3>
        <p className="mt-1 max-w-3xl text-sm text-foreground/70">
          Each approach chose a product and an issue for the same held-out CFPB complaints, which none of
          them saw while being built.
        </p>

        <div className="mt-4">
          <Unavailable message="The evaluation results are currently unavailable.">
            <Suspense fallback={<Skeleton className="h-64" />}>
              <Approaches />
            </Suspense>
          </Unavailable>
        </div>
      </section>

      <section aria-labelledby="threshold-heading">
        <h3 id="threshold-heading" className="text-lg font-semibold">
          Choosing the confidence threshold
        </h3>
        <p className="mt-1 max-w-3xl text-sm text-foreground/70">
          Answers below the threshold go to a person instead of being decided automatically. Raising it
          makes the answers kept more accurate, at the cost of more complaints to review.
        </p>

        <div className="mt-4">
          <Unavailable message="The threshold results are currently unavailable.">
            <Suspense fallback={<Skeleton className="h-[340px]" />}>
              <Threshold />
            </Suspense>
          </Unavailable>
        </div>
      </section>

      <section aria-labelledby="totals-heading">
        <h3 id="totals-heading" className="text-lg font-semibold">
          Pipeline so far
        </h3>
        <p className="mt-1 max-w-3xl text-sm text-foreground/70">
          Every complaint the live pipeline has handled, including the demo feed. Today means since midnight
          UTC, when the daily LLM limit resets.
        </p>

        <div className="mt-4">
          <Unavailable message="The pipeline totals are currently unavailable.">
            <Suspense fallback={<Skeleton className="h-52" />}>
              <Totals />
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

async function Threshold() {
  await connection();
  const { confidence_threshold: sweep } = await getEvalSummary();

  if (!sweep) {
    return <p className="text-sm text-foreground/60">No threshold sweep has been saved yet.</p>;
  }

  return (
    <>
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

async function Totals() {
  await connection();

  return <PipelineTotals stats={await getStats()} />;
}
