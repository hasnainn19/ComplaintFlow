import type { Approach } from "@/lib/api";
import { formatDecimal, formatDuration, formatPercent, formatUsd } from "@/lib/format";

const COLUMNS = [
  "Product accuracy",
  "Issue accuracy",
  "Issue macro-F1",
  "Cost per 1,000",
  "Median time",
  "95th percentile",
];

export function ApproachTable({ approaches }: { approaches: Approach[] }) {
  return (
    <div className="overflow-x-auto rounded-lg border border-foreground/10">
      <table className="w-full min-w-[44rem] text-sm">
        <thead className="bg-foreground/[0.03] text-left text-foreground/60">
          <tr>
            <th scope="col" className="px-4 py-3 font-medium">
              Approach
            </th>
            {COLUMNS.map((column) => (
              <th key={column} scope="col" className="px-4 py-3 text-right font-medium">
                {column}
              </th>
            ))}
          </tr>
        </thead>

        <tbody className="divide-y divide-foreground/10">
          {approaches.map((approach) => (
            <tr key={approach.approach} className={approach.in_use ? "bg-foreground/[0.03]" : undefined}>
              <th scope="row" className="px-4 py-3 text-left font-medium">
                {approach.label}
                {approach.in_use && (
                  <span className="ml-2 inline-block whitespace-nowrap rounded-full border border-foreground/20 px-2 py-0.5 text-xs font-normal">
                    In use
                  </span>
                )}
              </th>
              <td className="px-4 py-3 text-right tabular-nums">{formatPercent(approach.product_accuracy)}</td>
              <td className="px-4 py-3 text-right tabular-nums">{formatPercent(approach.issue_accuracy)}</td>
              <td className="px-4 py-3 text-right tabular-nums">{formatDecimal(approach.issue_macro_f1)}</td>
              <td className="px-4 py-3 text-right tabular-nums">{formatUsd(approach.cost_per_1000_usd)}</td>
              <td className="px-4 py-3 text-right tabular-nums">{formatDuration(approach.median_ms)}</td>
              <td className="px-4 py-3 text-right tabular-nums">{formatDuration(approach.p95_ms)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
